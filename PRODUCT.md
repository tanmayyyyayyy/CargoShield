# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

React, Vite, TypeScript, per the user's confirmed preference.

## Users

Cold-chain logistics operators monitoring multi-drop cargo in transit.

## Product Purpose

CargoShield demonstrates how to track simulated thermal exposure, estimate time to loss, compare it with uncertain arrival times, and recommend a route action before cargo is at risk.

## Positioning

It combines projected thermal exposure with ETA uncertainty and multi-drop route comparison in one operational decision flow.

## Operating Context

An operator monitors a live-feeling vehicle and its consignments, injects a scenario to inspect a changed decision, compares route plans, and reviews evidence. The current workspace has no Condense starter kit or project implementation; the first implementation is a clearly labeled simulation prototype.

## Capabilities and Constraints

- The supplied updated architecture defines deterministic exposure estimates, uncertainty bands, ETA risk, cause attribution, scenario controls, plan comparisons, and an evaluation harness.
- Simulator and estimator must use independent equations and parameters.
- Dashboard displays result data and does not calculate risk.
- Exposure parameters are illustrative simulation parameters, not validated science. Modeled avoidable loss is a scenario comparison, not measured savings.
- Condense integration and starter-kit fields remain undecided until the actual starter kit and event rules are available.

## Evidence on Hand

The only project evidence is the user's updated CargoShield architecture PDF. There are no real telemetry feeds, benchmarks, customer claims, or measured results in the workspace. Never fabricate them.

## Product Principles

- Put the next operational action and its reason in the first viewport.
- Show uncertainty and data quality with every projection.
- Keep simulation ground truth independent from the estimator.
- Make scenarios reproducible and label synthetic inputs.
- Tie performance and outcome claims to generated evaluation evidence.
