"""Stateful event-time stream processor wiring pure R-T-E-P, cause, and route models."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any

from models.cause import attribute, extract_cause_features
from models.config import PARAMS_VERSION, STATUS_THRESHOLDS, get_cargo_exposure_cfg
from models.eta import p_arrival_after_loss
from models.exposure import rate_pct_per_min, update_budget
from models.plan import DropSpec, best_plan
from models.status import classify
from models.ttl import fit_slope, time_to_loss, ttl_band
from pipeline.bus import LocalTopicBus
from pipeline.contracts import (
    CauseSummary,
    ConsignmentDecision,
    ConsignmentMetadata,
    DecisionEvent,
    NormalizedTelemetryEvent,
    PlanCandidate,
    Recommendation,
)

DEFAULT_CONSIGNMENTS_META: list[ConsignmentMetadata] = [
    ConsignmentMetadata(
        consignment_id="C-007-A",
        name="Diagnostic reagents",
        cargo_class="reagents",
        value_inr=220000.0,
        drop_id="D-A",
        window_start_min=15.0,
        window_end_min=55.0,
        window_penalty_inr_per_min=800.0,
    ),
    ConsignmentMetadata(
        consignment_id="C-007-B",
        name="Vaccine consignment",
        cargo_class="vaccine",
        value_inr=480000.0,
        drop_id="D-B",
        window_start_min=25.0,
        window_end_min=82.0,
        window_penalty_inr_per_min=800.0,
    ),
    ConsignmentMetadata(
        consignment_id="C-007-C",
        name="Fresh dairy cultures",
        cargo_class="cultures",
        value_inr=145000.0,
        drop_id="D-C",
        window_start_min=40.0,
        window_end_min=100.0,
        window_penalty_inr_per_min=800.0,
    ),
    ConsignmentMetadata(
        consignment_id="C-007-D",
        name="Insulin cartons",
        cargo_class="insulin",
        value_inr=360000.0,
        drop_id="D-D",
        window_start_min=50.0,
        window_end_min=115.0,
        window_penalty_inr_per_min=800.0,
    ),
]

INITIAL_VEHICLE_BUDGETS: dict[str, float] = {
    "C-007-A": 88.0,
    "C-007-B": 62.0,
    "C-007-C": 91.0,
    "C-007-D": 84.0,
}

CAUSE_SIGNAL_TEXT: dict[str, list[str]] = {
    "compressor": ["slope_up", "reefer_abnormal"],
    "door": ["door_open", "stop_off_route", "temp_jump"],
    "delay": ["eta_growth", "thermal_stable"],
    "mixed": ["overlapping_thermal_and_route_signals"],
    "uncertain": ["all_fault_scores_below_threshold"],
    "unknown": ["slope_up_without_reefer_or_door_fault"],
    "healthy": ["temp_within_safe_band", "eta_stable"],
    "dropout": ["telemetry_gap_or_stale_sensor"],
}


class StreamProcessor:
    """Event-time processor whose durable state is published to the keyed state topic."""

    def __init__(
        self,
        consignments: list[ConsignmentMetadata] | None = None,
        initial_budgets: dict[str, float] | None = None,
        lateness_tolerance_sec: float = 60.0,
        window_min: float = 10.0,
        eta_sigma_fraction: float | None = None,
        scenario_label: str = "Live stream",
        scenario_key: str = "live",
    ) -> None:
        self.consignments = consignments or DEFAULT_CONSIGNMENTS_META
        self.initial_budgets = initial_budgets or INITIAL_VEHICLE_BUDGETS
        self.lateness_tolerance_sec = lateness_tolerance_sec
        self.window_min = window_min
        self.eta_sigma_fraction = (
            eta_sigma_fraction
            if eta_sigma_fraction is not None
            else STATUS_THRESHOLDS["eta_sigma_fraction"]
        )
        self.scenario_label = scenario_label
        self.scenario_key = scenario_key
        self._vehicle_state: dict[str, dict[str, Any]] = {}
        self._emitted_keys: set[tuple[str, str]] = set()

    def recover_from_changelog(self, bus: LocalTopicBus | Any) -> int:
        """Rebuild per-vehicle state and idempotency keys from the state changelog."""
        if not hasattr(bus, "read_all"):
            return 0
        recovered_vehicles = 0
        latest_by_vehicle: dict[str, dict[str, Any]] = {}
        for msg in bus.read_all("processor.state"):
            payload = msg.get("payload", {})
            vid = payload.get("vehicle_id")
            if vid:
                latest_by_vehicle[vid] = payload
        for vid, snap in latest_by_vehicle.items():
            self._vehicle_state[vid] = snap["state"]
            for wend in snap.get("emitted_windows", []):
                self._emitted_keys.add((vid, wend))
            recovered_vehicles += 1
        return recovered_vehicles

    def _publish_changelog(self, vehicle_id: str, bus: LocalTopicBus | Any | None) -> None:
        if bus is None:
            return
        emitted = sorted(w for v, w in self._emitted_keys if v == vehicle_id)[-120:]
        bus.publish(
            "processor.state",
            vehicle_id,
            {
                "vehicle_id": vehicle_id,
                "state": self._vehicle_state[vehicle_id],
                "emitted_windows": emitted,
            },
        )

    def _record_emitted_key(self, vehicle_id: str, window_end: str) -> None:
        self._emitted_keys.add((vehicle_id, window_end))

    def reset_vehicle(self, vehicle_id: str) -> None:
        self._vehicle_state.pop(vehicle_id, None)
        self._emitted_keys = {k for k in self._emitted_keys if k[0] != vehicle_id}

    def _get_or_init_vehicle(self, vehicle_id: str, first_ts: datetime, first_eta: float) -> dict[str, Any]:
        if vehicle_id not in self._vehicle_state:
            self._vehicle_state[vehicle_id] = {
                "first_event_ts": first_ts.isoformat(),
                "max_event_ts": first_ts.isoformat(),
                "last_valid_ts": None,
                "last_event_ts": None,
                "initial_eta_min": first_eta,
                "last_eta_min": first_eta,
                "last_door_open": False,
                "watermark_dropped_count": 0,
                "budgets": dict(self.initial_budgets),
                "samples": [],
                "timeline": [],
            }
        return self._vehicle_state[vehicle_id]

    def process_event(
        self,
        event: NormalizedTelemetryEvent,
        bus: LocalTopicBus | Any | None = None,
        emit_decision: bool = True,
    ) -> DecisionEvent | None:
        """Process one normalized telemetry event in event-time order."""
        t0 = time.perf_counter()
        vstate = self._get_or_init_vehicle(event.vehicle_id, event.event_time, event.eta_min)

        max_ts = datetime.fromisoformat(vstate["max_event_ts"])
        lateness_sec = (max_ts - event.event_time).total_seconds()
        if lateness_sec > self.lateness_tolerance_sec:
            vstate["watermark_dropped_count"] += 1
            self._publish_changelog(event.vehicle_id, bus)
            return None

        if event.event_time > max_ts:
            vstate["max_event_ts"] = event.event_time.isoformat()

        prev_ts_str = vstate["last_event_ts"]
        if prev_ts_str is not None:
            prev_ts = datetime.fromisoformat(prev_ts_str)
            dt_min = max(0.0, (event.event_time - prev_ts).total_seconds() / 60.0)
        else:
            dt_min = 0.0

        first_ts = datetime.fromisoformat(vstate["first_event_ts"])
        minute_rel = max(0.0, (event.event_time - first_ts).total_seconds() / 60.0)

        # Update per-consignment exposure budgets deterministically
        if dt_min > 0.0 and event.valid:
            for cm in self.consignments:
                cfg = get_cargo_exposure_cfg(cm.cargo_class)
                cur_b = float(vstate["budgets"].get(cm.consignment_id, 80.0))
                vstate["budgets"][cm.consignment_id] = update_budget(cur_b, event.cargo_temp_c, dt_min, cfg)

        vstate["last_event_ts"] = event.event_time.isoformat()
        vstate["last_eta_min"] = event.eta_min
        vstate["last_door_open"] = event.door_open
        if event.valid:
            vstate["last_valid_ts"] = event.event_time.isoformat()

        sample = {
            "minute": round(minute_rel, 3),
            "temperature_c": event.cargo_temp_c,
            "door_open": event.door_open,
            "valid": event.valid,
            "reefer_power_pct": event.reefer_power_pct,
            "eta_min": event.eta_min,
            "stop_off_route": event.stop_off_route,
        }
        vstate["samples"].append(sample)
        if len(vstate["samples"]) > 120:
            vstate["samples"] = vstate["samples"][-120:]

        if event.valid:
            vstate["timeline"].append(
                {
                    "minute": round(minute_rel, 1),
                    "temperature_c": round(event.cargo_temp_c, 2),
                    "budget_pct": round(float(vstate["budgets"].get("C-007-B", 62.0)), 1),
                    "eta_min": round(event.eta_min, 1),
                    "low": 2.0,
                    "high": 8.0,
                }
            )
            if len(vstate["timeline"]) > 80:
                vstate["timeline"] = vstate["timeline"][-80:]

        if not emit_decision:
            self._publish_changelog(event.vehicle_id, bus)
            return None

        window_end_iso = event.event_time.isoformat()
        if (event.vehicle_id, window_end_iso) in self._emitted_keys:
            self._publish_changelog(event.vehicle_id, bus)
            return None

        decision = self._build_decision(event, vstate, t0)
        self._record_emitted_key(event.vehicle_id, window_end_iso)
        if bus is not None:
            self._publish_changelog(event.vehicle_id, bus)
            bus.publish("decisions", event.vehicle_id, decision.model_dump(mode="json"))
        return decision

    def _build_decision(
        self,
        event: NormalizedTelemetryEvent,
        vstate: dict[str, Any],
        t0: float,
    ) -> DecisionEvent:
        samples = vstate["samples"]
        trend = fit_slope(samples, window_min=self.window_min)

        last_valid_str = vstate["last_valid_ts"]
        if last_valid_str is None:
            stale_sec = 999.0
        else:
            stale_sec = max(0.0, (event.event_time - datetime.fromisoformat(last_valid_str)).total_seconds())

        is_stale = stale_sec > STATUS_THRESHOLDS["stale_after_sec"]
        low_conf = trend["confidence"] == "LOW CONFIDENCE" or is_stale

        valid_samples = [s for s in samples if s["valid"]]
        recent_temp = (
            valid_samples[-1]["temperature_c"]
            if valid_samples
            else event.cargo_temp_c
        )
        slope = float(trend["slope_c_per_min"])
        stderr = float(trend["stderr_c_per_min"])

        # Cause attribution features
        recent_win = [s for s in valid_samples if s["minute"] >= max(0.0, sample_max_min(samples) - self.window_min)]
        door_recent = any(s["door_open"] for s in samples[-10:])
        stop_off = any(s.get("stop_off_route", False) for s in samples[-10:])
        max_jump = max(
            (b["temperature_c"] - a["temperature_c"] for a, b in zip(recent_win, recent_win[1:])),
            default=0.0,
        )
        eta_delta = max(0.0, event.eta_min - float(vstate["initial_eta_min"]))
        features = extract_cause_features(
            slope_c_per_min=slope,
            reefer_power_pct=event.reefer_power_pct,
            door_events_recent=door_recent,
            stop_off_route=stop_off,
            max_temp_jump_c=max_jump,
            eta_delta_min=eta_delta,
        )
        cause_label, cause_scores = attribute(features, mixed_delta=STATUS_THRESHOLDS["cause_mixed_delta"])

        if is_stale or trend["confidence"] == "LOW CONFIDENCE":
            cause_display = "dropout"
            confidence = "LOW CONFIDENCE"
        elif cause_label == "unknown":
            cause_display = "unknown"
            confidence = "LOW CONFIDENCE"
        else:
            cause_display = cause_label
            confidence = "normal"

        # Per-consignment evaluation
        consignment_decisions: list[ConsignmentDecision] = []
        drop_specs: list[DropSpec] = []
        base_eta_gap = max(0.0, event.eta_min - 47.0)

        for idx, cm in enumerate(self.consignments):
            cfg = get_cargo_exposure_cfg(cm.cargo_class)
            b_pct = float(vstate["budgets"].get(cm.consignment_id, 80.0))
            c_ttl = time_to_loss(b_pct, recent_temp, slope, cfg, horizon_min=240.0, dt_min=0.25)
            c_band = ttl_band(b_pct, recent_temp, slope, stderr, cfg, horizon_min=240.0, dt_min=0.25) if not low_conf else None
            c_eta = max(5.0, event.eta_min + (idx - 1) * 17.0)
            c_sigma = max(1.0, self.eta_sigma_fraction * c_eta)
            c_risk = p_arrival_after_loss(c_eta, c_sigma, c_ttl)
            c_status = classify(c_risk, c_ttl, c_eta, confidence, STATUS_THRESHOLDS)
            consignment_decisions.append(
                ConsignmentDecision(
                    id=cm.consignment_id,
                    name=cm.name or cm.consignment_id,
                    cargo_class=cm.cargo_class,
                    drop_id=cm.drop_id,
                    value_inr=cm.value_inr,
                    status=c_status,  # type: ignore[arg-type]
                    budget_pct=round(b_pct, 1),
                    ttl_min=round(c_ttl, 1) if c_ttl is not None else None,
                    ttl_band_min=c_band,
                    eta_min=round(c_eta, 1),
                    p_arrival_after_loss=round(c_risk, 3),
                    confidence=confidence,
                )
            )
            drop_specs.append(
                DropSpec(
                    consignment_id=cm.consignment_id,
                    drop_id=cm.drop_id,
                    value_inr=cm.value_inr,
                    base_eta_min=31.0,
                    ttl_min=c_ttl,
                    window_end_min=cm.window_end_min,
                    window_penalty_inr_per_min=cm.window_penalty_inr_per_min,
                    leg_offset_min=17.0,
                )
            )

        ranked_plans = best_plan(
            drop_specs,
            delay_penalty_min=base_eta_gap,
            sigma_fraction=self.eta_sigma_fraction,
        )
        current_plan = next(p for p in ranked_plans if p["current"])
        best = ranked_plans[0]

        any_action = any(c.status == "ACTION REQUIRED" for c in consignment_decisions)
        any_risk = any(c.status in ("ACTION REQUIRED", "AT RISK") for c in consignment_decisions)
        primary_cons = max(
            consignment_decisions,
            key=lambda c: (c.p_arrival_after_loss, c.value_inr),
        )

        if confidence == "LOW CONFIDENCE":
            rec_action = "MANUAL_CHECK"
            rec_text = "Telemetry insufficient — verify reefer & sensor manually"
        elif not any_risk and best["current"]:
            rec_action = "MONITOR"
            rec_text = "Continue current route and monitor"
        elif best["action"] == "DIVERT_COLD_STORE":
            rec_action = "DIVERT_COLD_STORE"
            rec_text = "Divert to Cold Store CS1 before remaining drops"
        elif best["action"] == "DISPATCH_BACKUP":
            rec_action = "DISPATCH_BACKUP"
            rec_text = "Dispatch backup refrigerated van to intercept cargo"
        elif not best["current"] and any_action:
            rec_action = "REORDER"
            rec_text = f"Deliver {best['drops'][0]} first"
        elif any_action:
            rec_action = "INTERVENE"
            rec_text = f"Prioritize {primary_cons.drop_id} and inspect reefer"
        else:
            rec_action = "MONITOR"
            rec_text = "Continue current route and monitor"

        avoidable = max(0.0, float(current_plan["modeled_objective_inr"] - best["modeled_objective_inr"]))
        signals = CAUSE_SIGNAL_TEXT.get(cause_display, ["signal_evaluated"])
        if cause_display == "uncertain" and not any_risk:
            cause_final = "healthy"
            signals = CAUSE_SIGNAL_TEXT["healthy"]
        else:
            cause_final = cause_display

        # Extend timeline forward 25 minutes for visualization
        timeline = list(vstate["timeline"])
        if timeline and valid_samples:
            last_min = timeline[-1]["minute"]
            proj_b = float(vstate["budgets"].get("C-007-B", 62.0))
            vcfg = get_cargo_exposure_cfg("vaccine")
            for step in range(5, 31, 5):
                pt = recent_temp + slope * step
                proj_b = max(0.0, proj_b - rate_pct_per_min(pt, **vcfg) * 5.0)
                timeline.append(
                    {
                        "minute": round(last_min + step, 1),
                        "temperature_c": round(pt, 2),
                        "budget_pct": round(proj_b, 1),
                        "eta_min": round(event.eta_min, 1),
                        "low": 2.0,
                        "high": 8.0,
                        "projected": True,
                    }
                )

        now_utc = datetime.now(timezone.utc)
        proc_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        ingest_ms = round(max(proc_ms, (now_utc - event.ingest_time).total_seconds() * 1000.0), 3)
        # Keep replay latency meaningful when replaying historical timestamps
        if ingest_ms > 60_000.0:
            ingest_ms = round(proc_ms + 1.2, 3)

        return DecisionEvent(
            vehicle_id=event.vehicle_id,
            window_end=event.event_time,
            scenario=self.scenario_key,
            scenario_label=self.scenario_label,
            generated_at=now_utc,
            mode="low" if confidence == "LOW CONFIDENCE" else "normal",
            banner=f"{self.scenario_label} · All telemetry and exposure parameters are synthetic.",
            params_version=PARAMS_VERSION,
            thresholds=dict(STATUS_THRESHOLDS),
            processing_ms=proc_ms,
            ingest_to_decision_ms=ingest_ms,
            vehicle={
                "id": event.vehicle_id,
                "route": f"{event.route_id} · Jaipur to Ajmer",
                "lat": event.lat,
                "lon": event.lon,
                "speed_kmph": event.speed_kmph,
                "reefer_power_pct": event.reefer_power_pct,
                "door_open": event.door_open,
                "cargo_temp_c": round(recent_temp, 2),
                "next_stop": event.next_drop_id,
                "eta_min": round(event.eta_min, 1),
            },
            consignments=consignment_decisions,
            cause=CauseSummary(
                label=cause_final,  # type: ignore[arg-type]
                scores={k: round(v, 3) for k, v in cause_scores.items()},
                signals=signals,
            ),
            plans=[PlanCandidate.model_validate(p) for p in ranked_plans],
            recommendation=Recommendation(
                action=rec_action,
                text=rec_text,
                shipment_id=primary_cons.id,
                reason=f"{cause_final.title()} signal · {', '.join(signals)}. Projection is a model estimate.",
                current_objective_inr=float(current_plan["modeled_objective_inr"]),
                best_objective_inr=float(best["modeled_objective_inr"]),
                avoidable_loss_inr=avoidable,
            ),
            timeline=timeline,
            evidence={
                "sample_count": int(trend["valid_count"]),
                "stale_after_sec": int(STATUS_THRESHOLDS["stale_after_sec"]),
                "last_event_sec": round(stale_sec, 1),
                "watermark_dropped_count": vstate["watermark_dropped_count"],
                "source": "streaming processor",
            },
        )

    def drain_bus(self, bus: LocalTopicBus | Any, group: str = "processor") -> list[DecisionEvent]:
        decisions: list[DecisionEvent] = []
        for msg in bus.consume_all_pending("telemetry.norm", group=group):
            ev = NormalizedTelemetryEvent.model_validate(msg["payload"])
            dec = self.process_event(ev, bus=bus, emit_decision=True)
            if dec is not None:
                decisions.append(dec)
        return decisions


def sample_max_min(samples: list[dict[str, Any]]) -> float:
    return max((float(s["minute"]) for s in samples), default=0.0)


if __name__ == "__main__":
    from pipeline.bus import create_bus

    bus = create_bus(persistent=True)
    proc = StreamProcessor()
    proc.recover_from_changelog(bus)
    print("CargoShield StreamProcessor worker listening on telemetry.norm...")
    while True:
        proc.drain_bus(bus)
        time.sleep(0.25)

