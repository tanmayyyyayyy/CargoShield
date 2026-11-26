"""Consignment status classification pure function."""
from __future__ import annotations

from models.config import STATUS_THRESHOLDS


def classify(
    p_loss: float,
    ttl_min: float | None,
    eta_min: float,
    confidence: str,
    thresholds: dict[str, float] | None = None,
) -> str:
    """Classify consignment operational status from modeled risk, margin, and confidence."""
    th = thresholds or STATUS_THRESHOLDS
    if confidence == "LOW CONFIDENCE":
        return "LOW CONFIDENCE"
    if p_loss > th.get("action_min_risk", 0.30):
        return "ACTION REQUIRED"
    if ttl_min is None or (
        p_loss < th.get("safe_max_risk", 0.05)
        and (ttl_min - eta_min) > th.get("safe_min_margin_min", 20.0)
    ):
        return "SAFE"
    return "AT RISK"

