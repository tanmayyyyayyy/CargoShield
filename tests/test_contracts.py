"""Validation tests for JSON Schemas and Pydantic contracts."""
from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest
from pydantic import ValidationError

from pipeline.contracts import (
    ConsignmentMetadata,
    DecisionEvent,
    NormalizedTelemetryEvent,
    SimControlCommand,
)

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS_DIR = ROOT / "docs/schemas"


def test_normalized_telemetry_contract_and_schema() -> None:
    schema = json.loads((SCHEMAS_DIR / "telemetry_norm.schema.json").read_text())
    payload = {
        "vehicle_id": "TRK-007",
        "consignment_id": "C-007-B",
        "event_time": "2026-11-28T10:15:30Z",
        "ingest_time": "2026-11-28T10:15:31Z",
        "lat": 26.9124,
        "lon": 75.7873,
        "speed_kmph": 38.2,
        "cargo_temp_c": 5.7,
        "door_open": False,
        "reefer_power_pct": 62.0,
        "route_id": "R-12",
        "next_drop_id": "D-C",
        "eta_min": 58.0,
        "source": {"cargo_temp_c": "simulated", "lat": "simulated"},
    }
    jsonschema.validate(payload, schema)
    model = NormalizedTelemetryEvent.model_validate(payload)
    assert model.vehicle_id == "TRK-007"


def test_invalid_telemetry_rejected() -> None:
    with pytest.raises(ValidationError):
        NormalizedTelemetryEvent.model_validate({"vehicle_id": "", "cargo_temp_c": 200.0})


def test_consignment_window_validation() -> None:
    schema = json.loads((SCHEMAS_DIR / "consignment_metadata.schema.json").read_text())
    payload = {
        "consignment_id": "C-007-B",
        "cargo_class": "vaccine",
        "value_inr": 480000,
        "drop_id": "D-C",
        "window_start_min": 30,
        "window_end_min": 90,
        "window_penalty_inr_per_min": 800,
    }
    jsonschema.validate(payload, schema)
    cm = ConsignmentMetadata.model_validate(payload)
    assert cm.value_inr == 480000

    with pytest.raises(ValidationError):
        ConsignmentMetadata.model_validate({**payload, "window_end_min": 10})


def test_sim_control_and_decision_schemas() -> None:
    ctrl_schema = json.loads((SCHEMAS_DIR / "sim_control.schema.json").read_text())
    ctrl = {
        "vehicle_id": "TRK-007",
        "command": "compressor",
        "params": {"rate": 0.036},
        "issued_at": "2026-11-28T10:15:30Z",
    }
    jsonschema.validate(ctrl, ctrl_schema)
    SimControlCommand.model_validate(ctrl)

    dec_schema = json.loads((SCHEMAS_DIR / "decision_event.schema.json").read_text())
    dec = {
        "vehicle_id": "TRK-007",
        "window_end": "2026-11-28T10:16:00Z",
        "generated_at": "2026-11-28T10:16:00Z",
        "params_version": "cfg-2026-11-25-a",
        "processing_ms": 2.4,
        "consignments": [
            {
                "id": "C-007-B",
                "status": "ACTION REQUIRED",
                "budget_pct": 61.2,
                "ttl_min": 41.0,
                "ttl_band_min": [33.0, 52.0],
                "eta_min": 58.0,
                "p_arrival_after_loss": 0.87,
                "confidence": "normal",
            }
        ],
        "cause": {
            "label": "compressor",
            "scores": {"compressor": 0.81, "door": 0.02, "delay": 0.10},
            "signals": ["slope_up", "reefer_abnormal"],
        },
        "plans": [],
        "recommendation": {
            "action": "REORDER",
            "text": "Deliver Drop C first",
            "current_objective_inr": 480000,
            "best_objective_inr": 90000,
            "avoidable_loss_inr": 390000,
        },
    }
    jsonschema.validate(dec, dec_schema)
    DecisionEvent.model_validate(dec)

