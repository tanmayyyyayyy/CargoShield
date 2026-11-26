"""FastAPI streaming gateway: multi-truck simulation, fleet-level join, changelog recovery, WebSocket/SSE."""
from __future__ import annotations

import asyncio
import json
import os
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from pipeline.bus import TOPIC_PARTITIONS, create_bus
from pipeline.contracts import ControlCommandLiteral, SimControlCommand
from pipeline.explainer import publish_explanation
from pipeline.fleet_join import FleetJoinCoordinator
from pipeline.normalizer import TelemetryNormalizer
from pipeline.processor import StreamProcessor
from sim.simulator import SCRIPTED_SCENARIOS, simulate_vehicle_run

ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = ROOT / "results"

FLEET_ROUTES: dict[str, dict[str, Any]] = {
    "TRK-007": {
        "route": "R-12 · Jaipur to Ajmer",
        "lat_offset": 0.0,
        "lon_offset": 0.0,
        "default_scenario": "compressor",
        "seed": 1707,
        "warmup": 56,
    },
    "TRK-008": {
        # Nearby healthy relief vehicle on NH-48 corridor for cross-vehicle intercept demo
        "route": "R-08 · Jaipur Ring to Dudu",
        "lat_offset": -0.09,
        "lon_offset": -0.18,
        "default_scenario": "healthy",
        "seed": 4173,
        "warmup": 40,
    },
    "TRK-009": {
        "route": "R-19 · Pune to Mumbai",
        "lat_offset": -8.39,
        "lon_offset": -1.93,
        "default_scenario": "traffic",
        "seed": 3819,
        "warmup": 56,
    },
}


class ScenarioRequest(BaseModel):
    vehicle_id: str = Field(default="TRK-007", min_length=1)
    command: ControlCommandLiteral = "compressor"
    params: dict[str, Any] = Field(default_factory=dict)
    seed: int | None = None


class DLQTestRequest(BaseModel):
    vehicle_id: str = "TRK-007"
    cargo_temp_c: float = 999.0
    reason_hint: str = "manual_malformed_probe"


class GatewayRuntime:
    """In-memory latest decision store + multi-truck live streaming + fleet cross-vehicle join."""

    def __init__(self) -> None:
        self.bus = create_bus(persistent=False)
        self.normalizer = TelemetryNormalizer()
        self.processor = StreamProcessor()
        self.fleet_join = FleetJoinCoordinator()
        self.latest_decisions: dict[str, dict[str, Any]] = {}
        self.last_decision_at: dict[str, str] = {}
        self.active_scenarios: dict[str, str] = {}
        self.alert_history: list[dict[str, Any]] = []
        self.ws_clients: set[WebSocket] = set()
        self.sse_queues: set[asyncio.Queue[str]] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._lock = threading.Lock()
        self._replay_task: asyncio.Task[Any] | None = None
        self._live_task: asyncio.Task[Any] | None = None
        self._sim_events: dict[str, list[dict[str, Any]]] = {}
        self._sim_cursors: dict[str, int] = {}

        # Initialize healthy sibling trucks first so cross-vehicle join immediately sees live fleet positions
        for vid in ("TRK-008", "TRK-009", "TRK-007"):
            meta = FLEET_ROUTES[vid]
            self._load_scenario_stream(
                vid,
                meta["default_scenario"],
                seed=meta["seed"],
                warmup_steps=meta["warmup"],
            )

    def _load_scenario_stream(
        self,
        vehicle_id: str,
        scenario_key: str,
        seed: int = 1707,
        warmup_steps: int = 56,
    ) -> None:
        mapped = "healthy" if scenario_key == "reset" else scenario_key
        if mapped not in SCRIPTED_SCENARIOS:
            mapped = "compressor"
        meta = FLEET_ROUTES.get(vehicle_id, FLEET_ROUTES["TRK-007"])
        self.active_scenarios[vehicle_id] = mapped
        self.normalizer._seen = {k for k in self.normalizer._seen if k[0] != vehicle_id}
        self.processor.reset_vehicle(vehicle_id)
        self.processor.scenario_key = mapped
        self.processor.scenario_label = SCRIPTED_SCENARIOS[mapped][0]

        run = simulate_vehicle_run(vehicle_id=vehicle_id, scenario_key=mapped, seed=seed, duration_min=40)
        events = []
        for ev in run["telemetry"]:
            patched = dict(ev)
            patched["lat"] = round(ev["lat"] + meta["lat_offset"], 5)
            patched["lon"] = round(ev["lon"] + meta["lon_offset"], 5)
            patched["route_id"] = meta["route"].split(" · ")[0]
            events.append(patched)

        self._sim_events[vehicle_id] = events
        self._sim_cursors[vehicle_id] = 0
        self._step_events(vehicle_id, min(warmup_steps, len(events)), broadcast=False)

    def _step_events(self, vehicle_id: str, count: int = 1, broadcast: bool = True) -> dict[str, Any] | None:
        latest_payload: dict[str, Any] | None = None
        meta = FLEET_ROUTES.get(vehicle_id, FLEET_ROUTES["TRK-007"])
        with self._lock:
            events = self._sim_events.get(vehicle_id, [])
            cursor = self._sim_cursors.get(vehicle_id, 0)
            self.processor.scenario_key = self.active_scenarios.get(vehicle_id, "compressor")
            self.processor.scenario_label = SCRIPTED_SCENARIOS[self.processor.scenario_key][0]
            for _ in range(count):
                if cursor >= len(events):
                    break
                raw = dict(events[cursor])
                cursor += 1
                self.bus.publish("telemetry.raw", raw["vehicle_id"], raw)
                self.normalizer.drain_bus(self.bus)
                decisions = self.processor.drain_bus(self.bus)
                for dec in decisions:
                    exp = publish_explanation(dec, bus=self.bus)
                    payload = dec.model_dump(mode="json")
                    payload["vehicle"]["route"] = meta["route"]
                    if exp is not None:
                        payload["explanation"] = exp.model_dump(mode="json")
                    payload["fleet_join"] = self.fleet_join.evaluate_join(payload, bus=self.bus)
                    self.latest_decisions[dec.vehicle_id] = payload
                    self.last_decision_at[dec.vehicle_id] = datetime.now(timezone.utc).isoformat()
                    if dec.recommendation.action != "MONITOR":
                        self._record_alert(payload)
                    latest_payload = payload
            self._sim_cursors[vehicle_id] = cursor
        if broadcast and latest_payload is not None:
            self._schedule_broadcast(latest_payload)
        return latest_payload

    def _record_alert(self, payload: dict[str, Any]) -> None:
        vid = payload.get("vehicle_id", "TRK-007")
        rec = payload.get("recommendation", {})
        entry = {
            "id": f"{vid}-{payload.get('window_end', '')}",
            "vehicle_id": vid,
            "scenario": payload.get("scenario", ""),
            "action": rec.get("action", ""),
            "text": rec.get("text", ""),
            "cause": payload.get("cause", {}).get("label", ""),
            "avoidable_loss_inr": rec.get("avoidable_loss_inr", 0),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        if not self.alert_history or self.alert_history[-1]["id"] != entry["id"]:
            self.alert_history.append(entry)
            if len(self.alert_history) > 50:
                self.alert_history = self.alert_history[-50:]

    def crash_and_restart_processor(self) -> dict[str, Any]:
        """Simulate killing the stream processor and recovering all state from processor.state changelog."""
        with self._lock:
            budgets_before = {
                vid: dict(st.get("budgets", {}))
                for vid, st in self.processor._vehicle_state.items()
            }
            # Simulate hard process crash (new blank StreamProcessor with empty memory)
            new_proc = StreamProcessor()
            recovered_count = new_proc.recover_from_changelog(self.bus)
            self.processor = new_proc
            budgets_after = {
                vid: dict(st.get("budgets", {}))
                for vid, st in self.processor._vehicle_state.items()
            }
            return {
                "recovered_vehicles": recovered_count,
                "changelog_records": self.bus.count("processor.state"),
                "state_preserved": budgets_before == budgets_after and recovered_count > 0,
                "budgets_before": budgets_before.get("TRK-007", {}),
                "budgets_after": budgets_after.get("TRK-007", {}),
            }

    def _schedule_broadcast(self, payload: dict[str, Any]) -> None:
        if self._loop is None:
            return
        msg = json.dumps({"type": "decision", "data": payload})
        asyncio.run_coroutine_threadsafe(self._broadcast(msg), self._loop)

    async def _broadcast(self, msg: str) -> None:
        dead: list[WebSocket] = []
        for ws in list(self.ws_clients):
            try:
                await ws.send_text(msg)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.ws_clients.discard(ws)
        for q in list(self.sse_queues):
            await q.put(msg)

    async def start_background(self) -> None:
        self._loop = asyncio.get_running_loop()
        if os.getenv("CARGOSHIELD_DEMO_LOOP", "1") == "1":
            self._live_task = asyncio.create_task(self._live_loop())

    async def stop_background(self) -> None:
        for task in (self._live_task, self._replay_task):
            if task is not None:
                task.cancel()

    async def _live_loop(self) -> None:
        while True:
            await asyncio.sleep(1.5)
            for vid in ("TRK-008", "TRK-009", "TRK-007"):
                if self._sim_cursors.get(vid, 0) < len(self._sim_events.get(vid, [])):
                    payload = self._step_events(vid, 1, broadcast=False)
                    if payload is not None:
                        await self._broadcast(json.dumps({"type": "decision", "data": payload}))

    async def run_replay(self, speed: float = 1.0) -> int:
        replay_file = RESULTS_DIR / "demo_replay.jsonl"
        if not replay_file.exists():
            return 0
        lines = [json.loads(ln) for ln in replay_file.read_text().splitlines() if ln.strip()]
        delay = max(0.08, 0.8 / max(0.25, speed))
        for item in lines:
            vid = item.get("vehicle_id", "TRK-007")
            item["fleet_join"] = self.fleet_join.evaluate_join(item, bus=self.bus)
            self.latest_decisions[vid] = item
            self.last_decision_at[vid] = datetime.now(timezone.utc).isoformat()
            await self._broadcast(json.dumps({"type": "decision", "data": item}))
            await asyncio.sleep(delay)
        return len(lines)


runtime = GatewayRuntime()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await runtime.start_background()
    try:
        yield
    finally:
        await runtime.stop_background()


app = FastAPI(title="CargoShield Streaming Gateway", version="0.4.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "transport": os.getenv("CARGOSHIELD_TRANSPORT", "local"),
        "active_scenarios": runtime.active_scenarios,
        "vehicles": list(runtime.latest_decisions.keys()),
        "last_decision_at": runtime.last_decision_at,
    }


@app.get("/state")
def get_state() -> dict[str, Any]:
    return {
        "vehicles": runtime.latest_decisions,
        "last_decision_at": runtime.last_decision_at,
        "active_scenarios": runtime.active_scenarios,
    }


@app.get("/topics")
def get_topics() -> dict[str, Any]:
    if hasattr(runtime.bus, "topic_stats"):
        stats = runtime.bus.topic_stats()
        recent_dlq = runtime.bus.recent("telemetry.dlq", limit=5)
        recent_ctrl = runtime.bus.recent("sim.control", limit=5)
        recent_join = runtime.bus.recent("fleet.dispatch", limit=3)
    else:
        stats = {t: {"partitions": p, "count": 0, "per_partition": {}} for t, p in TOPIC_PARTITIONS.items()}
        recent_dlq, recent_ctrl, recent_join = [], [], []
    return {
        "topics": stats,
        "normalizer": {
            "valid_count": runtime.normalizer.valid_count,
            "dedupe_count": runtime.normalizer.dedupe_count,
            "dlq_count": runtime.normalizer.dlq_count,
        },
        "recent": {
            "telemetry.dlq": recent_dlq,
            "sim.control": recent_ctrl,
            "fleet.dispatch": recent_join,
        },
    }


@app.post("/dlq-test")
def trigger_dlq_test(req: DLQTestRequest) -> dict[str, Any]:
    bad_payload = {
        "vehicle_id": req.vehicle_id,
        "consignment_id": "C-007-B",
        "event_time": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "cargo_temp_c": req.cargo_temp_c,
        "probe": req.reason_hint,
    }
    runtime.bus.publish("telemetry.raw", req.vehicle_id, bad_payload)
    runtime.normalizer.drain_bus(runtime.bus)
    recent_dlq = runtime.bus.recent("telemetry.dlq", limit=1) if hasattr(runtime.bus, "recent") else []
    return {
        "routed_to_dlq": True,
        "dlq_count": runtime.normalizer.dlq_count,
        "latest_dlq": recent_dlq[-1] if recent_dlq else None,
    }


@app.post("/processor/crash-restart")
def simulate_processor_restart() -> dict[str, Any]:
    return runtime.crash_and_restart_processor()


@app.get("/evidence")
def get_evidence() -> dict[str, Any]:
    eval_json = RESULTS_DIR / "evaluation.json"
    eval_md = RESULTS_DIR / "evaluation.md"
    if not eval_json.exists():
        raise HTTPException(status_code=404, detail="Run eval/run_all.py to generate /results/evaluation.json")
    return {
        "evaluation": json.loads(eval_json.read_text()),
        "markdown": eval_md.read_text() if eval_md.exists() else "",
    }


@app.get("/alerts")
def get_alerts() -> dict[str, Any]:
    return {"alerts": list(reversed(runtime.alert_history[-25:]))}


@app.post("/scenario")
async def inject_scenario(req: ScenarioRequest) -> dict[str, Any]:
    cmd = SimControlCommand(
        vehicle_id=req.vehicle_id,
        command=req.command,
        params=req.params,
        seed=req.seed,
        issued_at=datetime.now(timezone.utc),
    )
    runtime.bus.publish("sim.control", cmd.vehicle_id, cmd.model_dump(mode="json"))

    seed_map = {
        "healthy": 4173,
        "reset": 4173,
        "compressor": 1707,
        "door": 2611,
        "traffic": 3819,
        "dropout": 5621,
        "unknown": 6923,
        "overlap": 7411,
    }
    chosen_seed = req.seed if req.seed is not None else seed_map.get(cmd.command, 1707)
    warmup_map = {
        "healthy": 36,
        "reset": 36,
        "door": 33,
        "dropout": 54,
    }
    warmup = warmup_map.get(cmd.command, 58)
    runtime._load_scenario_stream(cmd.vehicle_id, cmd.command, seed=chosen_seed, warmup_steps=warmup)
    latest = runtime.latest_decisions.get(cmd.vehicle_id)
    if latest is not None:
        await runtime._broadcast(json.dumps({"type": "decision", "data": latest}))
    return {"accepted": True, "command": cmd.model_dump(mode="json"), "decision": latest}


@app.post("/replay")
async def trigger_replay(speed: float = Query(default=1.0, ge=0.25, le=8.0)) -> dict[str, Any]:
    if runtime._replay_task is not None and not runtime._replay_task.done():
        runtime._replay_task.cancel()
    runtime._replay_task = asyncio.create_task(runtime.run_replay(speed=speed))
    return {"replaying": True, "speed": speed}


@app.websocket("/ws")
async def websocket_stream(ws: WebSocket) -> None:
    await ws.accept()
    runtime.ws_clients.add(ws)
    try:
        for decision in runtime.latest_decisions.values():
            await ws.send_text(json.dumps({"type": "decision", "data": decision}))
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        runtime.ws_clients.discard(ws)


@app.get("/events")
async def sse_stream() -> StreamingResponse:
    queue: asyncio.Queue[str] = asyncio.Queue()
    runtime.sse_queues.add(queue)
    for decision in runtime.latest_decisions.values():
        await queue.put(json.dumps({"type": "decision", "data": decision}))

    async def event_gen():
        try:
            while True:
                msg = await queue.get()
                yield f"data: {msg}\n\n"
        finally:
            runtime.sse_queues.discard(queue)

    return StreamingResponse(event_gen(), media_type="text/event-stream")
