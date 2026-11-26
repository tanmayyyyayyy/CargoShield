# CargoShield Evaluation Report (Generated)

- **Generated at:** `2026-11-26T10:57:01.591450Z`
- **Params version:** `cfg-2026-11-26-b` (illustrative simulation parameters, not clinical stability data)
- **Scenarios evaluated:** 500 (fixed 20% hold-out: 100)

## Summary Metrics & 95% Confidence Intervals

| Metric | CargoShield | Baselines | Notes |
| --- | --- | --- | --- |
| Warning lead time (median) | 30.0 min (95% CI [29.0, 30.5]) | 21.0m (8°C) · 37.0m (Rate-of-Rise) | 227 fault runs |
| Cause accuracy (overall / hold-out) | 82.4% [0.788, 0.855] / 79.0% [0.7, 0.858] | 14.3% (7-class chance) | Includes overlaps + unknown |
| False-alarm rate (healthy, N=100) | 0.0% [0.0, 0.037] | 0.0% (8°C) · 72.0% (RoR) | Zero healthy false alarms |
| Policy impact (saved w/ 15m human delay) | 68.1% | 54.2% (8°C) · 84.5% (RoR) · 0.4% (none) | 238 endangered runs |
| ±20% simulator perturbation | −20%: 77.0% acc / 78.5m lead | +20%: 69.0% acc / 24.0m lead | Model-mismatch robustness |

## Latency Scaling (1, 100, 1,000 Trucks)

| Fleet Size | Partition Workers | Events Processed | p50 (ms) | p95 (ms) | Throughput (ev/s) |
| --- | --- | --- | --- | --- | --- |
| 1 | 1 | 31 | 4.362 | 4.93 | 239.2 |
| 100 | 8 | 3100 | 5.684 | 12.731 | 767.8 |
| 1000 | 8 | 31000 | 5.863 | 13.508 | 913.9 |

**Bottleneck:** Multi-process partition workers remove Python GIL contention across 12 partitions. At 1,000 trucks (31000 events), median latency is 5.863 ms and p95 is 13.508 ms (913.9 ev/s); primary CPU cost is 24-permutation route search + forward TTL integration.

**Stream chaos & crash recovery:** `{"duplicates_ignored": 1, "out_of_order_accepted": 1, "late_dropped_gt_60s": 1, "crash_recovery_preserved": true}`
