# Configure 2026 workspace setup

This is an environment checklist based on participant-provided Official Rules V1.1. It does not claim that CargoShield has an assigned workspace or running Condense pipeline.

## Before the invite

- Do not create a separate Condense account for the hackathon. The organizer email says the team will receive workspace invites.
- Join the Configure Discord with the official invite, make the required team post, and monitor `#announcements`, `#rules`, `#hackathon-resources`, and the team's channel.
- Do not put credentials in this repository, screenshots, Kafka messages, or AI prompts.

## Environment check (26 November)

When the invite arrives:

1. Sign in with your own account; do not share passwords.
2. Confirm the workspace belongs to your team and note its assigned resource prefix.
3. Run the organizer-provided sample pipeline and verify topic access.
4. Save the starter kit and usage limits. Record the exact event schema and field provenance in `docs/starter-fields.md`.
5. Keep the assigned login and secrets outside git in a local ignored environment file. Never publish them or put sensitive information on the shared cluster.

If access or sample execution fails, ask in `#condense-help` with team ID, workspace/topic, exact error, time, and reproduction steps; do not include credentials.

## Build-window rules

- The project backend and pipeline must be created during the 48-hour window. Do not run or lightly modify this repository's pre-event Python backend as the submitted Condense solution. Use its concepts as a spec and keep genuine work history.
- Every topic, consumer group, connector, and other cluster resource must use the assigned team prefix. Stay within the published limits and the 10-connector maximum.
- Ingestion, processing, transformation, and routing must execute on Condense. Use only the organizer starter kit and allowed general-purpose libraries, SDKs, connectors, and templates. Ask in the official channel if a proposed integration boundary is unclear.
- Build reconnect/retry behavior for shared-cluster interruptions. The shared Kafka cluster has no availability or durability guarantee.
- Draft apps inactive for more than 3 hours may be deleted. Commit real implementation work to the genuine repository as you go.

See [the build topology](condense-build-plan.md) and [the full runbook](hackathon-runbook.md) for the event-window implementation and submission checklist.
