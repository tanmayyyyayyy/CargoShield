"""Integration tests for normalizer (DLQ, dedupe, units), processor (watermark, state, idempotency), and explainer."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from pipeline.bus import LocalTopicBus
from pipeline.contracts import NormalizedTelemetryEvent
from pipeline.explainer import generate_explanation
from pipeline.normalizer import TelemetryNormalizer
from pipeline.processor import StreamProcessor
from sim.simulator import simulate_vehicle_run


def test_normalizer_converts_units_dedupes_and_routes_dlq() -> None:
    bus = LocalTopicBus(base_dir=None)
    norm = TelemetryNormalizer()
    raw_f = {
        "vehicle_id": "TRK-007",
        "consignment_id": "C-007-B",
        "event_time": "2026-11-28T10:00:00Z",
        "lat": 26.9,
        "lon": 75.7,
        "speed_mph": 30.0,
        "cargo_temp_f": 41.0,  # 5.0 C
        "door_open": False,
        "reefer_power_pct": 75.0,
        "route_id": "R-12",
        "next_drop_id": "D-B",
        "eta_min": 45.0,
    }
    res1 = norm.process_event(raw_f, bus=bus)
    assert isinstance(res1, NormalizedTelemetryEvent)
    assert abs(res1.cargo_temp_c - 5.0) < 0.01
    assert abs(res1.speed_kmph - 48.28) < 0.1
    assert bus.count("telemetry.norm") == 1

    # Duplicate event ignored
    norm.process_event(raw_f, bus=bus)
    assert bus.count("telemetry.norm") == 1
    assert norm.dedupe_count == 1

    # Malformed event routed to DLQ
    norm.process_event({"vehicle_id": "TRK-007", "cargo_temp_c": 999.0}, bus=bus)
    assert bus.count("telemetry.dlq") == 1


def test_processor_watermark_idempotency_and_restart_persistence(tmp_path: Path) -> None:
    topic_dir = tmp_path / "topics"
    bus = LocalTopicBus(base_dir=topic_dir)
    proc = StreamProcessor(lateness_tolerance_sec=60.0)
    t0 = datetime(2026, 11, 25, 10, 0, 0, tzinfo=timezone.utc)

    def make_ev(dt_sec: int, temp: float = 12.0) -> NormalizedTelemetryEvent:
        ts = t0 + timedelta(seconds=dt_sec)
        return NormalizedTelemetryEvent(
            vehicle_id="TRK-007",
            consignment_id="C-007-B",
            event_time=ts,
            ingest_time=ts,
            lat=26.9,
            lon=75.7,
            speed_kmph=40.0,
            cargo_temp_c=temp,
            door_open=False,
            reefer_power_pct=40.0,
            route_id="R-12",
            next_drop_id="D-B",
            eta_min=55.0,
            source={"cargo_temp_c": "simulated"},
        )

    d1 = proc.process_event(make_ev(0), bus=bus)
    d2 = proc.process_event(make_ev(180), bus=bus)
    assert d1 is not None and d2 is not None
    b_after = next(c.budget_pct for c in d2.consignments if c.id == "C-007-B")
    assert b_after < 62.0

    # Late event > 60s behind max_event_time is dropped
    late = proc.process_event(make_ev(60), bus=bus)
    assert late is None

    # Idempotency: replaying same window_end returns None
    replay_dup = proc.process_event(make_ev(180), bus=bus)
    assert replay_dup is None

    # Restart from a fresh bus instance reading the persisted keyed changelog.
    proc_restarted = StreamProcessor(lateness_tolerance_sec=60.0)
    recovered_bus = LocalTopicBus(base_dir=topic_dir)
    assert proc_restarted.recover_from_changelog(recovered_bus) == 1
    d3 = proc_restarted.process_event(make_ev(360), bus=recovered_bus)
    assert d3 is not None
    b_resumed = next(c.budget_pct for c in d3.consignments if c.id == "C-007-B")
    assert b_resumed < b_after
    assert not (tmp_path / "proc.db").exists()


def test_demo_drift_transitions_safe_to_at_risk_to_action_required_and_changes_plan() -> None:
    run = simulate_vehicle_run("TRK-007", "demo_drift", seed=1707, duration_min=36)
    bus = LocalTopicBus(base_dir=None)
    norm = TelemetryNormalizer()
    proc = StreamProcessor(scenario_key="compressor", scenario_label="Compressor drift")

    statuses: list[str] = []
    actions: list[str] = []
    for raw in run["telemetry"]:
        bus.publish("telemetry.raw", raw["vehicle_id"], raw)
        norm.drain_bus(bus)
        for dec in proc.drain_bus(bus):
            cons_b = next(c for c in dec.consignments if c.id == "C-007-B")
            statuses.append(cons_b.status)
            actions.append(dec.recommendation.action)

    # Initial warmup has < 4 samples (LOW CONFIDENCE), then SAFE -> AT RISK -> ACTION REQUIRED
    assert "SAFE" in statuses
    assert "AT RISK" in statuses
    assert "ACTION REQUIRED" in statuses
    assert statuses.index("SAFE") < statuses.index("AT RISK") < statuses.index("ACTION REQUIRED")
    assert any(a != "MONITOR" for a in actions)

    # Async explainer works and respects label rule
    last_dec = proc.drain_bus(bus)
    assert last_dec == []
    # Explain latest decision from direct call
    bus2 = LocalTopicBus(base_dir=None)
    norm2 = TelemetryNormalizer()
    proc2 = StreamProcessor()
    decs = []
    for raw in run["telemetry"][:35]:
        bus2.publish("telemetry.raw", raw["vehicle_id"], raw)
        norm2.drain_bus(bus2)
        decs.extend(proc2.drain_bus(bus2))
    exp = generate_explanation(decs[-1])
    assert exp is not None
    assert exp.label == "Explanation, not decision."
    assert decs[-1].params_version in exp.text


def test_bus_partitioning_and_jsonl_crash_recovery(tmp_path: Path) -> None:
    from pipeline.bus import partition_for_key

    p1 = partition_for_key("TRK-007", 12)
    p2 = partition_for_key("TRK-007", 12)
    assert p1 == p2

    bus_dir = tmp_path / "topics"
    bus_a = LocalTopicBus(base_dir=bus_dir)
    bus_a.publish("telemetry.raw", "TRK-007", {"vehicle_id": "TRK-007", "seq": 1}, num_partitions=3)
    bus_a.publish("telemetry.raw", "TRK-008", {"vehicle_id": "TRK-008", "seq": 2}, num_partitions=3)

    # Simulate process restart with new LocalTopicBus reading same directory
    bus_b = LocalTopicBus(base_dir=bus_dir)
    assert bus_b.count("telemetry.raw") == 2
    msgs = bus_b.consume_all_pending("telemetry.raw", group="g1")
    assert len(msgs) == 2


def test_explainer_timeout_publishes_nothing(monkeypatch) -> None:
    import httpx
    from pipeline.contracts import DecisionEvent

    monkeypatch.setenv("GEMINI_API_KEY", "dummy-test-key")

    def raise_timeout(*args, **kwargs):
        raise httpx.ReadTimeout("simulated 2s timeout")

    monkeypatch.setattr(httpx, "post", raise_timeout)
    run = simulate_vehicle_run("TRK-007", "demo_drift", seed=1707, duration_min=15)
    bus = LocalTopicBus(base_dir=None)
    norm = TelemetryNormalizer()
    proc = StreamProcessor()
    decs = []
    for raw in run["telemetry"]:
        bus.publish("telemetry.raw", raw["vehicle_id"], raw)
        norm.drain_bus(bus)
        decs.extend(proc.drain_bus(bus))
    assert generate_explanation(decs[-1], timeout_sec=0.1) is None


def test_processor_changelog_topic_crash_recovery_without_sqlite() -> None:
    from pipeline.fleet_join import FleetJoinCoordinator

    bus = LocalTopicBus(base_dir=None)
    norm = TelemetryNormalizer()
    proc = StreamProcessor()
    run = simulate_vehicle_run("TRK-007", "demo_drift", seed=1707, duration_min=15)
    for raw in run["telemetry"]:
        bus.publish("telemetry.raw", raw["vehicle_id"], raw)
    norm.drain_bus(bus)
    decs = proc.drain_bus(bus)
    assert len(decs) > 10
    assert bus.count("processor.state") > 0

    budgets_before = dict(proc._vehicle_state["TRK-007"]["budgets"])
    # Kill processor and start a completely fresh in-memory processor
    restarted = StreamProcessor()
    recovered = restarted.recover_from_changelog(bus)
    assert recovered == 1
    assert restarted._vehicle_state["TRK-007"]["budgets"] == budgets_before

    # Cross-vehicle fleet join picks nearest healthy truck or cold store
    joiner = FleetJoinCoordinator()
    joiner.observe_decision(
        {
            "vehicle_id": "TRK-008",
            "vehicle": {"id": "TRK-008", "lat": 26.84, "lon": 75.62, "speed_kmph": 44.0, "door_open": False},
            "consignments": [{"id": "C-007-B", "status": "SAFE"}],
        }
    )
    endangered = decs[-1].model_dump(mode="json")
    endangered["consignments"][1]["status"] = "ACTION REQUIRED"
    endangered["consignments"][1]["ttl_min"] = 35.0
    res = joiner.evaluate_join(endangered, bus=bus)
    assert res["needs_relief"] is True
    assert res["selected_target"] is not None
    assert res["selected_target"]["target_id"] in {"TRK-008", "CS1"}
    assert bus.count("fleet.dispatch") >= 1

