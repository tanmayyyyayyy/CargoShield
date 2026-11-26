# CargoShield Condense Build Plan

**Preparation only, 26 November 2026.** This is a topology proposal, not a deployed or verified Condense pipeline. Under Official Rules V1.1, implement the qualifying project backend and pipeline from scratch during the published 28–29 November window. The current Python modules and metrics are prototype/specification material, not code to deploy or lightly modify for the entry. Reuse the frontend only with disclosure. Use the actual starter kit and Condense workspace; names below are logical labels, not claims about pre-provisioned topics or features.

## One-sentence product

For a dispatcher handling a simulated refrigerated shipment, CargoShield turns live vehicle telemetry into a transparent estimate of remaining safe-delivery time and the best available recovery action.

The differentiator is the **time-bounded recovery decision** (remaining exposure budget + ETA uncertainty + nearby assistance), not another temperature threshold alert. All temperature/Q10 assumptions remain illustrative; no clinical validity or financial savings are claimed.

## Proposed event flow

```mermaid
flowchart LR
    G[Condense starter-kit GPS/CAN generator] --> RAW[telemetry.raw]
    R[Reefer + door synthetic extension] --> RAW
    RAW --> V[Validate + normalize transform]
    V -->|valid| N[telemetry.normalized]
    V -->|invalid + reason| D[telemetry.dlq]
    N --> E[Enrich with simulated shipment + route context]
    E --> W[Event-time per-vehicle window/state]
    W --> P[Exposure, TTL, ETA-risk, cause, candidate plans]
    P --> DEC[shipment.decisions]
    POS[Latest fleet positions] --> J[Fleet assistance join]
    DEC --> J
    CS[Simulated cold-store locations] --> J
    J -->|action needed| A[dispatcher.alerts]
    J -->|evidence + all outcomes| OUT[decision.evidence]
```

## Logical topics and ownership

| Stream | Key / state scope | Purpose | Destination |
| --- | --- | --- | --- |
| `telemetry.raw` | starter-kit vehicle key | Original sample-generator events, plus clearly identified synthetic reefer/door fields | Normalization and validation |
| `telemetry.normalized` | vehicle ID | Canonical units, event ID, event time, quality flags and provenance | Enrichment and windowed logic |
| `telemetry.dlq` | event ID or vehicle ID, per platform support | Invalid record, original payload, rejection reason and processing time | Inspectable failure path; never silently drop |
| `fleet.positions` | vehicle ID | Latest valid position and freshness timestamp | Fleet-level assistance lookup |
| `shipment.decisions` | consignment ID (or vehicle ID if starter constraints require) | Deterministic per-window decision and evidence | Fleet join and dashboard feed |
| `dispatcher.alerts` | incident ID / consignment ID | Action-required transitions with recommended option and expiry | Dashboard notification feed |
| `decision.evidence` | consignment ID | Healthy, warning, degraded-input and recovery outcomes for replay/evaluation | Evidence view and audit |

Actual topic names, key support, schema mechanism, and retention/compaction settings must follow the workspace and event starter kit. Do not create a second non-Condense processing path for the judged pipeline.

## Processing stages

1. **Ingest using the supplied generator.** Run the starter GPS/CAN-like stream through the assigned Condense ingestion path. Add reefer temperature and door events only as sandboxed synthetic fields, with source/provenance labels. Do not replace or misrepresent the starter-kit data.
2. **Validate and normalize on Condense.** Implement this stage during the build window using the organizer starter kit and allowed libraries/templates. Require a vehicle key, event ID, timestamp and required measurements. Convert supported units; reject impossible values and malformed records into the DLQ with a reason. Make duplicates idempotent by event ID.
3. **Enrich and maintain event-time state.** Join only the minimum simulated manifest/route context. Window by event time and vehicle/consignment, not wall-clock arrival alone. Choose allowed lateness and late-event handling only after checking platform capabilities. A late event should either revise a still-open window or be routed to a named late-data outcome; never silently rewrite history.
4. **Compute the decision.** Keep the hot path deterministic: exposure budget, time-to-loss estimate/range, ETA-tail comparison, data-quality state, cause evidence and candidate actions. The model is a prototype assumption, not a validated shelf-life model. The dashboard consumes the decision; it does not calculate it.
5. **Join at fleet scope for recovery.** On action-required decisions, compare the incident position/time with the latest fresh positions of eligible backup trucks and simulated cold stores. Exclude the affected truck and stale/unknown positions; rank candidates by estimated rendezvous time and suitability. If the platform cannot safely expose a fleet snapshot/join, implement a bounded keyed stateful transform within Condense and disclose the exact method. If that cannot be implemented reliably in the build window, omit the feature rather than fake a live join in the UI.
6. **Route with explicit outcomes.** Send actionable transitions to the dispatcher alert stream, every decision plus evidence to the evidence stream, and invalid inputs to DLQ. Define healthy/no-action and degraded-input outputs as well as alerts.

## Event contract to map from the starter kit

Preserve the starter schema and document the transformation into this logical model. Do not assume these fields exist until checked.

| Logical field | Source/provenance label | Use |
| --- | --- | --- |
| `event_id`, `event_time`, `vehicle_id` | Starter field or generated wrapper (record which) | Idempotency, event-time ordering and partition key |
| `lat`, `lon`, `speed`, CAN-like signals | Starter field | Live position, route ETA and available vehicle context |
| `cargo_temp_c`, `door_open`, reefer status | Synthetic extension unless kit proves otherwise | Illustrative cold-chain exposure model |
| `consignment_id`, `cargo_class`, route, stops | Simulated manifest | Explicitly labeled scenario context |
| `ingest_time` | Ingestion metadata if available | Event-to-alert measurement; state which timestamps are included |

Record the original field, type/unit, provenance, transform, validation rule and missing-value behavior in `docs/starter-fields.md` once the starter kit is open.

## Reliability and demonstration checks

- **Duplicates:** replay an event ID; verify one state contribution and no duplicate alert transition.
- **Out of order / late:** inject a bounded delay; show the configured watermark/lateness behavior and resulting metric.
- **Malformed:** send a missing timestamp or invalid temperature; show the payload and reason on the DLQ path, with no decision contamination.
- **Stale GPS/sensor:** show a degraded/unknown state and suppress unsupported recovery recommendations.
- **Processor restart:** use only platform-supported state/changelog/replay semantics; kill/restart a worker and verify a before/after state plus replay behavior. Never claim zero state loss without a measured restart test.
- **Throughput/latency:** on the event workspace, report event count, simulated vehicle count, duration, event-to-alert definition, p50/p95, throughput and observed errors. Do not reuse local Redpanda or SQLite figures as Condense measurements.
- **Fleet join:** demonstrate one affected shipment, at least one unavailable/stale candidate and one viable nearest resource; include the freshness and distance/time basis in the displayed explanation.
- **Backup recording:** capture the Condense graph, live topic traffic, dispatcher decision and one failure path. Keep an offline local UI video clearly labeled as fallback, not as proof of Condense operation.

## 48-hour build order

1. **Prove a starter event enters and exits Condense.** Begin project backend/pipeline implementation only after the window opens. Capture the assigned sample and topic/connector details.
2. **Implement normalization, validation and DLQ.** Test one valid, one duplicate and one malformed event.
3. **Implement event-time decision state and alert routing.** Keep one shipment scenario end-to-end before expanding the UI.
4. **Add the fleet recovery join if the stream path is stable.** It is the strongest mobility differentiator, but must not jeopardize eligibility-critical flow.
5. **Connect the dashboard to Condense outputs.** Remove or visually disable local simulation controls in the qualifying demo path.
6. **Measure failure behavior and latency; record a backup video; submit early.** Keep claims tied to the exact workspace, sample size and build-window implementation.

## Reuse and provenance gate

Apply Official Rules V1.1 strictly: this checkout is preparation/specification only; build the event backend and streaming pipeline from scratch during the window. The frontend may be reused if disclosed. Treat pre-event models and simulator as reference material only unless organizers explicitly approve reusing them; disclose all reuse and preserve evidence of actual build work. The workspace has no `.git` directory, so its current history cannot establish provenance. Restore the genuine repository history before submission. Do not manufacture timestamps, squash history to imply fresh work, or label prior code as newly built.
