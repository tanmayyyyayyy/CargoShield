"""Reproducibility, isolation, and fault-injector tests for /sim."""
from __future__ import annotations

import ast
from pathlib import Path

from sim.faults import (
    compressor_drift,
    door_event,
    overlap,
    sensor_dropout,
    traffic_jam,
)
from sim.simulator import simulate_fleet, simulate_vehicle_run

ROOT = Path(__file__).resolve().parents[1]


def test_sim_never_imports_models() -> None:
    for py_file in (ROOT / "sim").glob("*.py"):
        tree = ast.parse(py_file.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("models"), f"{py_file} imports {alias.name}"
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert not mod.startswith("models"), f"{py_file} imports from {mod}"


def test_same_seed_gives_identical_output() -> None:
    run1 = simulate_vehicle_run("TRK-007", "demo_drift", seed=1707, duration_min=30)
    run2 = simulate_vehicle_run("TRK-007", "demo_drift", seed=1707, duration_min=30)
    assert run1 == run2


def test_fault_overlap_and_fleet_flag() -> None:
    prof = overlap(
        compressor_drift(0.03),
        door_event(10.0, 4.0),
        traffic_jam(1.7),
        sensor_dropout(5.0),
    )
    assert prof.primary_cause == "mixed"
    assert set(prof.labels) == {"compressor", "door", "delay", "dropout"}

    fleet = simulate_fleet(trucks=3, scenario_key="demo_traffic", seed=99, duration_min=15)
    assert len(fleet) == 3
    assert [r["vehicle_id"] for r in fleet] == ["TRK-007", "TRK-008", "TRK-009"]

