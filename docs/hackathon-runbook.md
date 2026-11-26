# Configure 2026: CargoShield runbook

**Prepared 26 November 2026 from the participant-provided Official Rules V1.1 and organizer email.** This is a preparation plan, not a claim that CargoShield currently qualifies or runs on Condense.

## Rules that govern this project

- The official build window is **Saturday 28 November, 12:00 AM IST through Sunday 29 November, 11:59 PM IST**. The kickoff webinar is Friday 27 November at 9:30 PM IST.
- The project's **backend and pipeline must be built during the 48-hour window**. Do not start or deploy the existing Python backend/pipeline as the hackathon implementation, and do not lightly modify it into the submission pipeline. Use it and its results only as a local prototype, design reference, and test specification. Reimplement the judged ingestion, transformations, processing, and routing during the window.
- **Prebuilt frontend code may be reused if disclosed.** General-purpose libraries, SDKs, connectors, and organizer starter templates may be used and disclosed. AI tools are allowed; disclose which tools were used, what they produced, and how the team checked the output. Keep real authorship and commit history; never fabricate timestamps or commit history.
- Ingestion, processing, transformation, and routing must run on Condense. The project must demonstrate real-time behavior, solve a defined mobility problem, and use synthetic or licensed data in a sandbox. Do not control vehicles, alter safety settings, or touch live infrastructure.
- Every member must join the Configure Discord. The team leader submits the final Google Form pinned in `#announcements`; Discord posts do not count as submissions.
- The organizer email says **do not sign up for Condense**; the team will receive an invite. Wait for that invite and use the assigned workspace and resource prefix. At the environment check, sign in, run the sample pipeline, and verify topic access. Do not use another team's resources.
- The shared Kafka service is hackathon-only and has no availability/durability guarantee. Use the assigned team prefix for topics, consumer groups, and other resources; keep credentials and sensitive data off the cluster; build reconnect/retry handling; stay within published limits and the 10-connector cap. Draft apps inactive for over 3 hours may be deleted, so commit work as you go.

The architecture PDFs and existing CargoShield source are project design material. The provided rulebook controls hackathon eligibility. The current checkout has **no `.git` directory**, so it cannot verify or preserve the original repository history; restore the genuine repository metadata before relying on this workspace for submission. Do not initialize a replacement history that could misrepresent when work was done.

## Current readiness

- **Already prepared:** reusable frontend prototype, cold-chain product framing, synthetic local simulator, deterministic model experiments, evaluation scripts, schemas, and a proposed Condense topology.
- **Not qualifying evidence:** the current FastAPI/Python pipeline, local topic bus, local restart test, local latency numbers, and local UI demo. None proves Condense execution.
- **Still needed:** official invite/workspace and team prefix; environment check; starter kit inspection; fresh Condense backend/pipeline implementation during the window; public repository with real history; permissive license; judge-accessible pipeline; architecture and AI/reuse disclosure; demo video up to 5 minutes; completed submission form.

## Before kickoff

1. Join the official Discord via the organizer-provided invite/community page, confirm every team member is present, and create the required team post. Watch `#announcements`, `#rules`, and `#hackathon-resources`.
2. Wait for the Condense invite. At the environment check, verify the assigned team workspace, run the organizer's sample pipeline, and test topic access. Never paste workspace credentials into AI tools or commit them.
3. Recover the original GitHub repository and its real history. Keep the repository private while building. Confirm the team name, registration/team ID, eligibility declarations, and who submits.
4. Prepare a disclosure ledger: prebuilt frontend and its authors; existing code used only as a prototype/spec (or any reuse expressly approved); third-party packages/assets and licenses; AI tools and contributions; outside help; synthetic data provenance. If any reuse boundary is unclear, ask in `#general-queries` and follow the written official answer.
5. Decide on a permissive repository license allowed by the rules (MIT, Apache-2.0, or another organizer-approved option). Check that all code/assets can legally be submitted under it.

### Disclosure notes to complete before submission

- **Prebuilt work:** Identify the reusable frontend, who wrote it, and any UI templates/assets. State that the existing backend/pipeline was prototype/specification only and describe the backend/pipeline actually built during the event window.
- **AI tools:** List every AI tool the team actually used, what it generated or changed (code, research, design, writing), and how a team member verified it. Do not copy this template as a claim; fill it from the team's real activity.
- **Libraries/data/help:** List third-party libraries, connectors, templates, model/data/media sources and licenses, plus any substantial help from outside the team. State that generated telemetry is synthetic or identify the licensed source.
- **Build provenance:** Give the submitted full commit SHA and preserve the genuine event-window commits and authors.

## Build window: eligibility first, then polish

1. Start the event backend/pipeline only after the published window opens. Commit genuine work as it happens. Use the actual starter kit and assigned team prefix; record the starter event fields, units, licenses, and provenance.
2. Prove one live event traverses a Condense ingestion path, transformation/validation, stateful decision stage, and routed output. Show live topic traffic and a visible malformed-event/DLQ path if supported. Keep all required processing on Condense; do not substitute a local worker or decorative broker connection.
3. Add the cold-chain synthetic extension and one deterministic time-bounded recovery decision. Use the prebuilt frontend only as disclosed; adapt it to display actual Condense output. Add the fleet relief join only after the eligibility-critical path works.
4. Test duplicates, late/out-of-order events, malformed input, stale telemetry, reconnects, and worker restart using the platform's actual supported state/replay behavior. Measure event-to-alert latency and throughput on Condense and label the environment, event count, and sample size.
5. Keep within the connector/topic limits and commit before inactive drafts can be deleted. Rehearse the actual workspace and record a backup video (maximum 5 minutes) showing the mobility scenario, input, running Condense pipeline, transformed output, and user-facing decision. Identify simulated parts honestly.

## Submission checklist (team leader, before 29 Nov 11:59 PM IST)

- [ ] Team ID/name, final team members, and leader contact.
- [ ] Project title, short description, defined target user, and mobility problem.
- [ ] Judge-accessible Condense pipeline link or clear access instructions; never put passwords in the form.
- [ ] Architecture diagram with sources, Condense stages, topics/queue, outputs, app, and external services.
- [ ] Demo video link (up to 5 minutes) and optional live app link.
- [ ] Public GitHub URL and exact full commit SHA; repository public by submission and at least until winners are announced.
- [ ] README with setup, dependencies, configuration names (no secrets), data generator, reproduction steps, limitations, and next steps.
- [ ] Write-up covering problem, solution, Condense usage, stack, challenges, limitations, and next steps.
- [ ] Reuse, third-party license, AI-tool/output/checking, and outside-help disclosures.
- [ ] Permissive license file; secrets, API keys, tokens, passwords, and personal data removed. Revoke any secret ever committed.
- [ ] Check links from a private browser window; submit early through the pinned Google Form and save its receipt/commit SHA.

## Local preparation commands

These commands exercise only the pre-event prototype; they do not satisfy the Condense requirement:

```sh
make test
make build
make eval
make demo
```
