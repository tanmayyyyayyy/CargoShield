# CargoShield — 90-Second Local Prototype Rehearsal

**Preparation only. Do not use this as the hackathon submission video.** This runs the pre-event local simulator/backend, not Condense. The final video (up to 5 minutes) must show the actual Condense pipeline and starter-kit input, transformed output, user-facing result, and clearly identified simulated data.

Run `make demo` before starting and open `http://localhost:5173`. Keep the UI in clean default mode (toggle `Technical details` in the sidebar if judges ask for raw probabilities/thresholds).

- **0:00–0:10 — The Problem (`All Normal`):**
  Click **`TRK-007`** and click **`All Normal`**.
  Say: *"Our prototype explores the gap between a fixed temperature alert and a useful recovery decision. This screen is driven by simulated local telemetry."*

- **0:10–0:30 — Slow Cooling Weakness:**
  Click **`Cooling Weakness`**.
  Point to the **Temperature & Forecast** chart and **Will cargo arrive before it warms up?** bar: *"In our local synthetic evaluation, the prototype warned at a median 30 minutes before the simulator's budget exhaustion, compared with 21 minutes for the fixed 8°C baseline. These are simulation results, not Condense or clinical measurements."*

- **0:30–0:55 — Cross-Vehicle Fleet Join & Route Decision:**
  Point to the **ACTION NEEDED NOW** card, the **Cross-Vehicle Fleet Join (`fleet.dispatch`)** banner, and the **Live Fleet & Corridor Map** showing healthy sibling **`TRK-008`** and Cold Store **`CS1`**.
  Say: *"In this local prototype, the simulated fleet join compares the affected shipment with simulated nearby vehicles and cold stores. The hackathon version must rebuild and demonstrate this processing on Condense."*

- **0:55–1:10 — Door Twist & Sensor Failure Honesty:**
  Click **`Door Left Open`**, then **`Sensor Offline`**.
  Say: *"These are synthetic failure cases. The prototype marks stale inputs as low signal rather than presenting an unsupported confident estimate."*

- **1:10–1:30 — Evidence, 1,000-Truck Scale & Live Crash Recovery:**
  Click **`Evidence & Stream`**.
  Point to **79.0% hold-out cause accuracy (N=100)**, **68.1% simulated consignments saved under a 15-minute reaction delay**, and **13.508 ms p95 in the local 1,000-truck benchmark**. State that these are prototype-only figures. The local restart and DLQ controls are not proof of Condense recovery or routing.
