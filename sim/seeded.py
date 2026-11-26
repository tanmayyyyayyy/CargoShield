"""Compatibility wrapper around sim.simulator for seeded scenario telemetry."""
from __future__ import annotations

from sim.simulator import SCRIPTED_SCENARIOS, simulate_vehicle_run

SCENARIOS = {
    "compressor": {"label": "Compressor drift", "fault": "compressor", "seed": 1707},
    "door": {"label": "Door event", "fault": "door", "seed": 2611},
    "traffic": {"label": "Traffic delay", "fault": "delay", "seed": 3819},
    "healthy": {"label": "Healthy route", "fault": "healthy", "seed": 4173},
    "dropout": {"label": "Sensor dropout", "fault": "dropout", "seed": 5621},
    "unknown": {"label": "Unmodeled insulation fault", "fault": "unknown", "seed": 6923},
    "overlap": {"label": "Overlapping compressor + traffic", "fault": "mixed", "seed": 7411},
}


def make_samples(key: str) -> list[dict]:
    """Return simplified sample dicts for legacy callers while keeping /sim isolated from /models."""
    seed = SCENARIOS[key]["seed"]
    sim_key = key if key in SCRIPTED_SCENARIOS else "healthy"
    run = simulate_vehicle_run(vehicle_id="TRK-007", scenario_key=sim_key, seed=seed, duration_min=30)
    samples = []
    for idx, ev in enumerate(run["telemetry"]):
        samples.append(
            {
                "minute": idx,
                "temperature_c": ev["cargo_temp_c"],
                "door_open": ev["door_open"],
                "valid": ev["valid"],
                "reefer_power_pct": ev["reefer_power_pct"],
                "eta_min": ev["eta_min"],
                "stop_off_route": ev["stop_off_route"],
            }
        )
    return samples
