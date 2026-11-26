"""Optional asynchronous LLM explainer service.

HARD RULES:
- Never blocks or modifies decisions on the hot path.
- Consumes emitted DecisionEvent objects and writes a 2-sentence plain-English
  summary strictly restating fields already present in the DecisionEvent.
- Hard 2.0-second timeout on external LLM calls; on timeout or error, publishes nothing.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone

import httpx

from pipeline.bus import LocalTopicBus
from pipeline.contracts import DecisionEvent, ExplanationEvent


def _deterministic_restatement(decision: DecisionEvent) -> str:
    """Restate decision fields without inventing any new numbers or claims."""
    primary = next(
        (c for c in decision.consignments if c.id == decision.recommendation.shipment_id),
        decision.consignments[0],
    )
    ttl_txt = f"{primary.ttl_min:.0f} min" if primary.ttl_min is not None else "beyond horizon"
    return (
        f"{primary.id} ({primary.status}) has {primary.budget_pct:.1f}% exposure budget remaining "
        f"with projected TTL {ttl_txt} vs {primary.eta_min:.0f} min ETA due to {decision.cause.label}. "
        f"Recommended action: {decision.recommendation.text} "
        f"(modeled objective INR {decision.recommendation.best_objective_inr:,.0f} vs "
        f"current INR {decision.recommendation.current_objective_inr:,.0f}, params {decision.params_version})."
    )


def generate_explanation(decision: DecisionEvent, timeout_sec: float = 2.0) -> ExplanationEvent | None:
    """Generate a non-blocking explanation; returns None if optional remote LLM fails/times out."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if api_key:
        prompt = (
            "Summarize this cold-chain decision in exactly 2 plain-English sentences. "
            "Use ONLY numbers and labels present in the JSON; do not invent any metric.\n"
            f"JSON: {decision.model_dump_json(include={'vehicle_id', 'params_version', 'cause', 'recommendation', 'consignments'})}"
        )
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"gemini-2.0-flash:generateContent?key={api_key}"
        )
        try:
            resp = httpx.post(
                url,
                json={"contents": [{"parts": [{"text": prompt}]}]},
                timeout=timeout_sec,
            )
            resp.raise_for_status()
            data = resp.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
            return ExplanationEvent(
                vehicle_id=decision.vehicle_id,
                window_end=decision.window_end,
                text=text,
                source="gemini_async",
                generated_at=datetime.now(timezone.utc),
            )
        except Exception:
            # Spec rule: if the LLM call fails or times out in 2s, publish nothing.
            return None

    return ExplanationEvent(
        vehicle_id=decision.vehicle_id,
        window_end=decision.window_end,
        text=_deterministic_restatement(decision),
        source="deterministic_summary",
        generated_at=datetime.now(timezone.utc),
    )


def publish_explanation(
    decision: DecisionEvent,
    bus: LocalTopicBus | Any | None = None,
) -> ExplanationEvent | None:
    exp = generate_explanation(decision)
    if exp is not None and bus is not None:
        bus.publish("explanations", decision.vehicle_id, exp.model_dump(mode="json"))
    return exp


if __name__ == "__main__":
    import time
    from pipeline.bus import create_bus

    bus = create_bus(persistent=True)
    print("CargoShield Async Explainer listening on decisions...")
    while True:
        for msg in bus.consume_all_pending("decisions", group="explainer"):
            dec = DecisionEvent.model_validate(msg["payload"])
            publish_explanation(dec, bus=bus)
        time.sleep(0.5)

