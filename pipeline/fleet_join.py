"""Cross-vehicle streaming join: matches endangered trucks to nearest live healthy truck or cold store."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from pipeline.bus import LocalTopicBus


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in km between two WGS84 coordinates."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


@dataclass(frozen=True)
class ColdStoreHub:
    hub_id: str
    name: str
    lat: float
    lon: float
    dock_turnaround_min: float = 10.0


COLD_STORE_HUBS: list[ColdStoreHub] = [
    ColdStoreHub("CS1", "Bagru Cold Hub", 26.8650, 75.6500),
    ColdStoreHub("CS2", "Kishangarh Cold Hub", 26.5850, 74.8670),
    ColdStoreHub("CS-DEL", "Mahipalpur Cold Hub", 28.5300, 77.1100),
    ColdStoreHub("CS-PUN", "Talegaon Cold Hub", 18.6900, 73.6500),
]


class FleetJoinCoordinator:
    """Materializes live vehicle state across partitions and joins endangered trucks with nearest relief."""

    def __init__(self, cold_stores: list[ColdStoreHub] | None = None) -> None:
        self.cold_stores = cold_stores or COLD_STORE_HUBS
        self.live_vehicles: dict[str, dict[str, Any]] = {}

    def observe_decision(self, decision: dict[str, Any]) -> None:
        vid = decision.get("vehicle_id") or decision.get("vehicle", {}).get("id")
        if not vid:
            return
        veh = decision.get("vehicle", {})
        cons = decision.get("consignments", [])
        statuses = {c.get("status") for c in cons}
        is_healthy = (
            "ACTION REQUIRED" not in statuses
            and "LOW CONFIDENCE" not in statuses
            and not veh.get("door_open", False)
        )
        self.live_vehicles[vid] = {
            "vehicle_id": vid,
            "lat": float(veh.get("lat", 26.9124)),
            "lon": float(veh.get("lon", 75.7873)),
            "speed_kmph": float(veh.get("speed_kmph", 42.0)),
            "route": veh.get("route", ""),
            "healthy_for_intercept": is_healthy,
            "free_capacity_pct": 65.0 if is_healthy else 0.0,
            "statuses": sorted(s for s in statuses if s),
        }

    def evaluate_join(
        self,
        decision: dict[str, Any],
        bus: LocalTopicBus | Any | None = None,
    ) -> dict[str, Any]:
        """Join endangered vehicle against all live healthy sibling vehicles & cold stores."""
        self.observe_decision(decision)
        vid = decision.get("vehicle_id") or decision.get("vehicle", {}).get("id", "TRK-007")
        veh = decision.get("vehicle", {})
        v_lat = float(veh.get("lat", 26.9124))
        v_lon = float(veh.get("lon", 75.7873))

        cons = decision.get("consignments", [])
        min_ttl = min((c["ttl_min"] for c in cons if c.get("ttl_min") is not None), default=None)
        needs_relief = any(c.get("status") == "ACTION REQUIRED" for c in cons)

        candidates: list[dict[str, Any]] = []
        for other_id, info in self.live_vehicles.items():
            if other_id == vid or not info["healthy_for_intercept"]:
                continue
            dist_km = haversine_km(v_lat, v_lon, info["lat"], info["lon"])
            intercept_speed = max(25.0, (info["speed_kmph"] + 45.0) * 0.5)
            # Mutual rendezvous intercept closes distance faster than stationary hub
            intercept_eta_min = round((dist_km / intercept_speed) * 60.0 + 4.0, 1)
            candidates.append(
                {
                    "target_type": "backup_truck",
                    "target_id": other_id,
                    "target_label": f"Backup Truck {other_id} (live GPS)",
                    "lat": info["lat"],
                    "lon": info["lon"],
                    "distance_km": round(dist_km, 2),
                    "intercept_eta_min": intercept_eta_min,
                    "feasible_before_ttl": min_ttl is None or intercept_eta_min < min_ttl,
                }
            )

        for cs in self.cold_stores:
            dist_km = haversine_km(v_lat, v_lon, cs.lat, cs.lon)
            drive_eta_min = round((dist_km / 42.0) * 60.0 + cs.dock_turnaround_min, 1)
            candidates.append(
                {
                    "target_type": "cold_store",
                    "target_id": cs.hub_id,
                    "target_label": f"{cs.hub_id} · {cs.name}",
                    "lat": cs.lat,
                    "lon": cs.lon,
                    "distance_km": round(dist_km, 2),
                    "intercept_eta_min": drive_eta_min,
                    "feasible_before_ttl": min_ttl is None or drive_eta_min < min_ttl,
                }
            )

        candidates.sort(key=lambda c: c["intercept_eta_min"])
        best = candidates[0] if candidates else None
        join_result = {
            "joined_vehicles_count": len(self.live_vehicles),
            "needs_relief": needs_relief,
            "selected_target": best,
            "candidates": candidates[:4],
            "healthy_siblings": [
                {
                    "vehicle_id": k,
                    "lat": v["lat"],
                    "lon": v["lon"],
                    "route": v["route"],
                }
                for k, v in sorted(self.live_vehicles.items())
                if k != vid and v["healthy_for_intercept"]
            ],
        }
        if bus is not None and needs_relief and best is not None:
            bus.publish("fleet.dispatch", vid, {"vehicle_id": vid, **join_result})
        return join_result

