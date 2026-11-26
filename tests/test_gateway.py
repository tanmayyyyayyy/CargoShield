"""FastAPI gateway endpoint, multi-truck fleet join, changelog crash-restart, DLQ, and WebSocket tests."""
from __future__ import annotations

from fastapi.testclient import TestClient

from pipeline.gateway import app


def test_gateway_health_state_fleet_join_crash_restart_dlq_and_ws() -> None:
    with TestClient(app) as client:
        h = client.get("/health")
        assert h.status_code == 200
        assert h.json()["status"] == "ok"

        s = client.get("/state")
        assert s.status_code == 200
        vehicles = s.json()["vehicles"]
        assert {"TRK-007", "TRK-008", "TRK-009"}.issubset(set(vehicles.keys()))
        assert vehicles["TRK-007"]["fleet_join"] is not None
        assert vehicles["TRK-007"]["fleet_join"]["selected_target"] is not None

        inj = client.post("/scenario", json={"vehicle_id": "TRK-007", "command": "door"})
        assert inj.status_code == 200
        data = inj.json()
        assert data["accepted"] is True
        assert data["decision"]["cause"]["label"] == "door"

        bad_inj = client.post("/scenario", json={"vehicle_id": "TRK-007", "command": "nonexistent"})
        assert bad_inj.status_code == 422

        crash = client.post("/processor/crash-restart")
        assert crash.status_code == 200
        assert crash.json()["state_preserved"] is True
        assert crash.json()["recovered_vehicles"] >= 3

        dlq = client.post("/dlq-test", json={"vehicle_id": "TRK-007", "cargo_temp_c": 999.0})
        assert dlq.status_code == 200
        assert dlq.json()["routed_to_dlq"] is True
        assert dlq.json()["dlq_count"] >= 1

        topics = client.get("/topics")
        assert topics.status_code == 200
        assert topics.json()["topics"]["telemetry.dlq"]["count"] >= 1
        assert topics.json()["topics"]["processor.state"]["count"] >= 1
        assert topics.json()["topics"]["decisions"]["count"] >= 1

        ev = client.get("/evidence")
        assert ev.status_code == 200
        assert "evaluation" in ev.json()

        rep = client.post("/replay?speed=4.0")
        assert rep.status_code == 200
        assert rep.json()["replaying"] is True

        with client.websocket_connect("/ws") as ws:
            msg = ws.receive_json()
            assert msg["type"] == "decision"
            assert msg["data"]["vehicle_id"] in {"TRK-007", "TRK-008", "TRK-009"}
