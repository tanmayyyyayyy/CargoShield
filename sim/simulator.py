"""Independent ground-truth multi-drop cold-chain simulator.

STRICT ISOLATION RULE: This module MUST NOT import anything from /models.
Truth physics, true thermal damage curve, noise, bias, and ETA errors are independent.
"""
from __future__ import annotations

import argparse
import json
import math
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sim.faults import (
    FaultProfile,
    compressor_drift,
    door_event,
    overlap,
    sensor_dropout,
    traffic_jam,
    unknown_fault,
)

# Ground-truth consignment manifests (separate from estimator config)
DEFAULT_CONSIGNMENTS: list[dict[str, Any]] = [
    {
        "consignment_id": "C-007-A",
        "name": "Diagnostic reagents",
        "cargo_class": "reagents",
        "value_inr": 220000.0,
        "drop_id": "D-A",
        "window_start_min": 15.0,
        "window_end_min": 55.0,
        "window_penalty_inr_per_min": 800.0,
        "initial_true_budget_pct": 88.0,
    },
    {
        "consignment_id": "C-007-B",
        "name": "Vaccine consignment",
        "cargo_class": "vaccine",
        "value_inr": 480000.0,
        "drop_id": "D-B",
        "window_start_min": 25.0,
        "window_end_min": 82.0,
        "window_penalty_inr_per_min": 800.0,
        "initial_true_budget_pct": 62.0,
    },
    {
        "consignment_id": "C-007-C",
        "name": "Fresh dairy cultures",
        "cargo_class": "cultures",
        "value_inr": 145000.0,
        "drop_id": "D-C",
        "window_start_min": 40.0,
        "window_end_min": 100.0,
        "window_penalty_inr_per_min": 800.0,
        "initial_true_budget_pct": 91.0,
    },
    {
        "consignment_id": "C-007-D",
        "name": "Insulin cartons",
        "cargo_class": "insulin",
        "value_inr": 360000.0,
        "drop_id": "D-D",
        "window_start_min": 50.0,
        "window_end_min": 115.0,
        "window_penalty_inr_per_min": 800.0,
        "initial_true_budget_pct": 84.0,
    },
]

SCRIPTED_SCENARIOS: dict[str, tuple[str, FaultProfile]] = {
    "healthy": ("Healthy route", FaultProfile(labels=("healthy",))),
    "compressor": ("Compressor drift", compressor_drift(rate=0.036, start_min=8.0)),
    "demo_drift": ("Compressor drift", compressor_drift(rate=0.036, start_min=8.0)),
    "door": ("Door event", door_event(start=12.0, duration=5.0, off_route=True)),
    "demo_door": ("Door event", door_event(start=12.0, duration=5.0, off_route=True)),
    "traffic": ("Traffic delay", traffic_jam(multiplier=1.75, start_min=6.0)),
    "demo_traffic": ("Traffic delay", traffic_jam(multiplier=1.75, start_min=6.0)),
    "dropout": ("Sensor dropout", sensor_dropout(minutes=10.0, start_min=20.0)),
    "unknown": ("Unmodeled insulation fault", unknown_fault(heat_c_per_min=0.14, start_min=10.0)),
    "overlap": (
        "Overlapping compressor + traffic",
        overlap(compressor_drift(rate=0.030, start_min=8.0), traffic_jam(multiplier=1.65, start_min=6.0)),
    ),
}

BASE_TIME = datetime(2026, 11, 25, 10, 0, 0, tzinfo=timezone.utc)


def _true_damage_rate_pct_per_min(temp_c: float, cargo_class: str, damage_scale: float = 1.0) -> float:
    """Hidden ground-truth thermal damage curve (non-Q10 logistic+quadratic form)."""
    safe_hi = {"cultures": 6.5, "dairy": 6.0, "frozen": -15.0, "produce": 12.0}.get(cargo_class, 8.0)
    safe_lo = {"cultures": 1.5, "dairy": 1.0, "frozen": -22.0, "produce": 4.0}.get(cargo_class, 2.0)
    over = max(0.0, temp_c - safe_hi)
    under = max(0.0, safe_lo - temp_c)
    excursion = max(over, under)
    # Different mathematical shape from estimator's Q10 exponential:
    base_wear = 0.08 if cargo_class == "vaccine" else 0.06
    nonlinear = 0.42 * (excursion ** 1.38) + 1.65 * (1.0 / (1.0 + math.exp(-(excursion - 3.0))))
    if excursion <= 0.0:
        return base_wear * damage_scale
    return (base_wear + nonlinear) * damage_scale


def simulate_vehicle_run(
    vehicle_id: str = "TRK-007",
    scenario_key: str = "compressor",
    fault_profile: FaultProfile | None = None,
    seed: int = 1707,
    duration_min: int = 40,
    dt_min: float = 0.5,
    horizon_truth_min: int = 180,
    param_perturbation_pct: float = 0.0,
) -> dict[str, Any]:
    """Run an independent seeded simulation for one multi-drop vehicle.

    Returns both telemetry events (schema-compatible) and hidden ground truth.
    Supports param_perturbation_pct (e.g. +/-0.20) for model-mismatch sensitivity testing.
    """
    rng = random.Random(seed)
    if fault_profile is None:
        label, profile = SCRIPTED_SCENARIOS[scenario_key]
    else:
        label = scenario_key.replace("_", " ").title()
        profile = fault_profile

    # Hidden vehicle physical parameters (intentionally distinct from estimator defaults)
    p_scale = 1.0 + param_perturbation_pct
    k_insul = rng.uniform(0.015, 0.019) * p_scale
    door_k = rng.uniform(0.11, 0.15) * p_scale
    cool_coeff = rng.uniform(0.51, 0.58) / max(0.5, p_scale)
    cal_bias_c = rng.uniform(-0.10, 0.14)
    base_ambient_c = rng.uniform(24.0, 29.0) + 2.0 * param_perturbation_pct
    temp_c = rng.uniform(3.8, 4.3)
    power = 0.78  # nominal normalized cooling effort (0..1)
    base_eta_min = 47.0
    damage_scale = max(0.6, 1.0 + param_perturbation_pct)

    lat = 26.9124
    lon = 75.7873

    true_budgets = {c["consignment_id"]: float(c["initial_true_budget_pct"]) for c in DEFAULT_CONSIGNMENTS}
    true_loss_time_min: dict[str, float | None] = {c["consignment_id"]: None for c in DEFAULT_CONSIGNMENTS}

    telemetry_events: list[dict[str, Any]] = []
    truth_timeline: list[dict[str, Any]] = []

    total_steps = int(horizon_truth_min / dt_min)
    for step_idx in range(total_steps + 1):
        minute = step_idx * dt_min
        ambient_c = base_ambient_c + 2.5 * math.sin(minute / 45.0)

        door_open = (
            profile.door_start_min is not None
            and profile.door_start_min <= minute < (profile.door_start_min + profile.door_duration_min)
        )
        stop_off_route = door_open and profile.door_off_route

        if profile.compressor_drift_per_min > 0 and minute >= profile.compressor_start_min:
            power = max(0.14, power - profile.compressor_drift_per_min * dt_min)

        unmodeled = (
            profile.unknown_heat_c_per_min
            if (profile.unknown_heat_c_per_min > 0 and minute >= profile.unknown_start_min)
            else 0.0
        )

        # Thermostat modulation prevents healthy reefer from over-cooling below 3.8 C setpoint
        effective_power = power * max(0.25, min(1.0, (temp_c - 3.4) / 1.4)) if profile.compressor_drift_per_min == 0 else power
        dtemp = (
            k_insul * (ambient_c - temp_c)
            + door_k * (ambient_c - temp_c) * (1.0 if door_open else 0.0)
            - cool_coeff * effective_power
            + unmodeled
        ) * dt_min
        temp_c = max(2.4 if profile.primary_cause == "healthy" else -30.0, min(55.0, temp_c + dtemp))

        # Update true hidden exposure budgets
        for c in DEFAULT_CONSIGNMENTS:
            cid = c["consignment_id"]
            if true_budgets[cid] > 0.0:
                dmg = _true_damage_rate_pct_per_min(temp_c, c["cargo_class"], damage_scale=damage_scale) * dt_min
                true_budgets[cid] = max(0.0, true_budgets[cid] - dmg)
                if true_budgets[cid] <= 0.0 and true_loss_time_min[cid] is None:
                    true_loss_time_min[cid] = round(minute, 2)

        in_dropout = (
            profile.dropout_start_min is not None
            and profile.dropout_start_min <= minute < (profile.dropout_start_min + profile.dropout_duration_min)
        )
        # Occasional random packet drop (2%) even in healthy runs, never drops initial points
        random_drop = minute > 3 and rng.random() < 0.02
        valid = not in_dropout and not random_drop

        # Traffic-driven travel time & noisy ETA forecast
        if profile.traffic_multiplier > 1.0 and minute >= profile.traffic_start_min:
            eta_drift = (profile.traffic_multiplier - 1.0) * 1.15
            speed_kmph = max(6.0, 44.0 / profile.traffic_multiplier + rng.gauss(0.0, 2.0))
        else:
            eta_drift = 0.05
            speed_kmph = 0.0 if door_open else max(18.0, 46.0 + rng.gauss(0.0, 2.5))

        true_eta_min = max(5.0, base_eta_min + max(0.0, minute - 6.0) * eta_drift)
        noisy_eta_min = max(5.0, true_eta_min + rng.gauss(0.0, 1.4 if profile.traffic_multiplier <= 1.0 else 3.2))

        if not door_open:
            lat += 0.0022 * (speed_kmph / 45.0)
            lon += 0.0029 * (speed_kmph / 45.0)

        truth_timeline.append(
            {
                "minute": round(minute, 2),
                "true_temp_c": round(temp_c, 3),
                "ambient_c": round(ambient_c, 2),
                "true_power": round(power, 3),
                "door_open": door_open,
                "true_budgets_pct": {k: round(v, 2) for k, v in true_budgets.items()},
                "true_eta_min": round(true_eta_min, 2),
            }
        )

        if minute <= duration_min:
            observed_temp = temp_c + cal_bias_c + rng.gauss(0.0, 0.045)
            event_ts = BASE_TIME + timedelta(minutes=minute)
            ingest_ts = event_ts + timedelta(milliseconds=rng.randint(120, 480))
            telemetry_events.append(
                {
                    "vehicle_id": vehicle_id,
                    "consignment_id": "C-007-B",
                    "event_time": event_ts.isoformat().replace("+00:00", "Z"),
                    "ingest_time": ingest_ts.isoformat().replace("+00:00", "Z"),
                    "lat": round(lat, 5),
                    "lon": round(lon, 5),
                    "speed_kmph": round(speed_kmph, 1),
                    "cargo_temp_c": round(observed_temp, 3),
                    "door_open": door_open,
                    "reefer_power_pct": round(power * 100.0, 1),
                    "route_id": "R-12",
                    "next_drop_id": "D-B",
                    "eta_min": round(noisy_eta_min, 1),
                    "valid": valid,
                    "stop_off_route": stop_off_route,
                    "source": {
                        "vehicle_id": "simulated",
                        "lat": "simulated",
                        "lon": "simulated",
                        "speed_kmph": "simulated",
                        "cargo_temp_c": "simulated",
                        "door_open": "simulated",
                        "reefer_power_pct": "simulated",
                        "eta_min": "simulated",
                    },
                }
            )

    return {
        "vehicle_id": vehicle_id,
        "scenario": scenario_key,
        "scenario_label": label,
        "seed": seed,
        "consignments_meta": DEFAULT_CONSIGNMENTS,
        "telemetry": telemetry_events,
        "ground_truth": {
            "seed": seed,
            "injected_causes": list(profile.labels),
            "primary_cause": profile.primary_cause,
            "true_loss_time_min": true_loss_time_min,
            "timeline": truth_timeline,
        },
    }


def simulate_fleet(
    trucks: int = 1,
    scenario_key: str = "compressor",
    seed: int = 1707,
    duration_min: int = 40,
) -> list[dict[str, Any]]:
    """Simulate a fleet of N trucks with deterministic per-truck seeds."""
    runs: list[dict[str, Any]] = []
    for idx in range(trucks):
        vid = f"TRK-{idx + 7:03d}"
        run = simulate_vehicle_run(
            vehicle_id=vid,
            scenario_key=scenario_key,
            seed=seed + idx * 31,
            duration_min=duration_min,
        )
        runs.append(run)
    return runs


def main() -> None:
    parser = argparse.ArgumentParser(description="CargoShield independent telemetry simulator")
    parser.add_argument("--scenario", default="demo_drift", choices=sorted(SCRIPTED_SCENARIOS))
    parser.add_argument("--seed", type=int, default=1707)
    parser.add_argument("--trucks", type=int, default=1)
    parser.add_argument("--duration-min", type=int, default=40)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    runs = simulate_fleet(
        trucks=args.trucks,
        scenario_key=args.scenario,
        seed=args.seed,
        duration_min=args.duration_min,
    )
    payload = {"scenario": args.scenario, "seed": args.seed, "trucks": args.trucks, "runs": runs}
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(payload, indent=2) + "\n")
        print(f"Wrote {args.trucks} simulated run(s) to {args.out}")
    else:
        print(json.dumps({"scenario": args.scenario, "seed": args.seed, "trucks": args.trucks,
                          "events_per_truck": len(runs[0]["telemetry"]),
                          "primary_cause": runs[0]["ground_truth"]["primary_cause"],
                          "true_loss_time_min": runs[0]["ground_truth"]["true_loss_time_min"]}, indent=2))


if __name__ == "__main__":
    main()

