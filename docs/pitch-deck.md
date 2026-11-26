# CargoShield — Configure 2026 Pitch Notes & Judge Q&A

## Problem
A fixed temperature alert can miss cumulative exposure and delivery delays. Dispatch teams need to compare the cargo risk estimate with uncertain arrival time while a route can still change. CargoShield demonstrates that decision flow using synthetic scenarios.

## Solution
**CargoShield** is a cold-chain mobility prototype. The checked-in version uses a local simulator; a Condense workspace connection has not yet been verified. For an event pitch, only call it a Condense solution after the required pipeline runs end-to-end in the assigned workspace. On every telemetry window keyed by `vehicle_id`, it computes:
1. **R**emaining thermal exposure budget (`%/min` dual-sided Q10 model, persisted across restarts)
2. **T**ime-to-loss (`TTL`) forward integration with `±1 SE` uncertainty band (door-open samples excluded)
3. **E**TA tail risk (`p_arrival_after_loss`)
4. **P**lan ranking across all drop permutations (up to 720), cold-store diversion, and backup vehicle dispatch
5. **Root-cause attribution** (`compressor`, `door`, `delay`, `mixed`, `unknown`)

## Preliminary Local Simulation Evidence (`results/evaluation.json`, `cfg-2026-11-25-a`)
- **+10.2 min earlier warning:** `32.8 min` median lead time before budget exhaustion vs `22.5 min` for an `8°C` threshold.
- **74.0% overall / 71.4% on 7 fixed hold-out scenarios**. This small synthetic set is exploratory; 14.3% is only a uniform-random reference.
- **Healthy-run false alarm rate:** `10.0%` (1 of 10 seeded healthy runs); this remains an active tuning target.
- **Scale measured at 1 / 50 / 300 trucks:** `p50` remains `~2.2–2.7 ms`; at 300 trucks across 12 partitions, `p95` is `132.36 ms` (`430.6 ev/s`), with Python thread GIL contention visible at the tail.

## Judge Q&A Cheat-Sheet
- **What does the synthetic evaluation show?** `/sim` never imports `/models` (verified by AST test), uses different thermal physics & damage curves, holds out 20% of fault scenarios, and exposes two deliberate `LOW CONFIDENCE` failure cases (`dropout`, `unknown`).
- **Why streaming instead of batch?** Door openings, compressor drift, and traffic spikes happen mid-route; decisions and drop reordering must update within seconds.
- **Why no LLM in the hot path?** Routing decisions must be deterministic, testable with Hypothesis property tests, and sub-3ms median. An optional async LLM explainer only restates fields afterwards (`Explanation, not decision.`, 2s timeout).
- **What changes with real fleet data?** Swap simulated telemetry provenance in `docs/starter-fields.md` with Condense starter-kit fields, calibrate `base_pct_per_min` and `Q10` with shipper stability curves, and plug live routing APIs into `eta_min`.
- **Business model:** Per-vehicle SaaS subscription for cold-chain fleets, starting with high-value pharma & dairy multi-drop corridors.



## Event compliance

The current local metrics and optional Kafka-compatible adapter are not proof of Condense deployment. Official Rules V1.1 require ingestion, processing, transformation, and routing to run on Condense, and the backend/pipeline must be built during the 28–29 November window. Reuse the frontend only with disclosure; treat pre-event backend, simulator, and model code as specification material unless organizers explicitly approve otherwise. Use [the runbook](hackathon-runbook.md) to prepare and verify the qualifying end-to-end demo.
