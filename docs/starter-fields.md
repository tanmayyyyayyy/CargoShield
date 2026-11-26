# Starter-Kit vs Simulated Field Provenance

> **Honesty notice:** As of `2026-11-26`, the official Configure 2026 Condense starter kit has not been mapped into this repository. Therefore, **the prototype fields below are simulated**. Once the assigned starter kit is inspected, update the `Provenance` column and `sim/simulator.py`'s source map to show exactly which fields come from the kit.

| Field | Unit / Type | Expected Source | Current Provenance | Notes |
| --- | --- | --- | --- | --- |
| `vehicle_id` | string | Starter kit GPS/CAN | `simulated` | Key used to partition all Kafka/Condense topics |
| `consignment_id` | string | Consignment manifest | `simulated` | Multi-drop ID (`C-007-A`..`C-007-D`) |
| `event_time` | ISO-8601 UTC | Starter kit telemetry | `simulated` | Used for event-time watermark (60s lateness tolerance) |
| `ingest_time` | ISO-8601 UTC | Normalizer / broker | `simulated` | Used to measure ingest-to-decision latency |
| `lat`, `lon` | degrees (WGS84) | Starter kit GPS | `simulated` | Normalized to decimal degrees |
| `speed_kmph` | km/h | Starter kit GPS/CAN | `simulated` | Normalizer converts `speed_mph` -> `speed_kmph` if needed |
| `cargo_temp_c` | °C | Extended reefer sensor | `simulated` | Normalizer converts `cargo_temp_f` -> `cargo_temp_c` if needed |
| `door_open` | boolean | Extended door contact | `simulated` | Used to exclude door-open points from slope fit |
| `reefer_power_pct` | % (0-100) | Extended CAN/reefer | `simulated` | Used by cause attribution (`compressor`) |
| `route_id` | string | Route manifest | `simulated` | Active corridor identifier (`R-12`) |
| `next_drop_id` | string | Route manifest | `simulated` | Next scheduled stop (`D-A`..`D-D`) |
| `eta_min` | minutes | Routing / GPS ETA | `simulated` | Noisy forecast of remaining arrival time |
| `stop_off_route` | boolean | Geofence / route check | `simulated` | Used by cause attribution (`door`) |

