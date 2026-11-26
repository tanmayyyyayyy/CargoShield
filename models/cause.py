"""Cause attribution pure engine for compressor, door, delay, mixed, unknown/uncertain."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CauseFeatures:
    """Normalized [0, 1] signal features extracted from an event window."""

    slope_up: float
    reefer_abnormal: float
    door_open: float
    stop_off_route: float
    temp_jump: float
    eta_growth: float


def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, float(x)))


def extract_cause_features(
    slope_c_per_min: float,
    reefer_power_pct: float,
    door_events_recent: bool,
    stop_off_route: bool,
    max_temp_jump_c: float,
    eta_delta_min: float,
    nominal_reefer_pct: float = 60.0,
) -> CauseFeatures:
    """Normalize raw window statistics into [0, 1] cause features."""
    slope_up = _clamp01(slope_c_per_min / 0.11)
    # Compressor fault shows either abnormally low cooling effort (<55%) or stressed (>95%) without cooling.
    if reefer_power_pct < nominal_reefer_pct:
        reefer_abnormal = _clamp01((nominal_reefer_pct - reefer_power_pct) / 25.0)
    else:
        reefer_abnormal = 0.0
    door_open = 1.0 if door_events_recent else 0.0
    off_route = 1.0 if stop_off_route else 0.0
    temp_jump = _clamp01((max_temp_jump_c - 0.18) / 0.35)
    eta_growth = _clamp01(eta_delta_min / 15.0)
    return CauseFeatures(
        slope_up=slope_up,
        reefer_abnormal=reefer_abnormal,
        door_open=door_open,
        stop_off_route=off_route,
        temp_jump=temp_jump,
        eta_growth=eta_growth,
    )


def attribute(
    features: CauseFeatures,
    mixed_delta: float = 0.20,
    min_signal: float = 0.18,
) -> tuple[str, dict[str, float]]:
    """Score compressor, door, and delay causes and return (label, scores).

    Explicitly detects mixed (top two within mixed_delta), unknown (unexplained warming),
    and uncertain (all signals below threshold).
    """
    scores = {
        "compressor": round(features.slope_up * features.reefer_abnormal * (1.0 - 0.85 * features.door_open), 4),
        "door": round(features.door_open * max(0.45, features.stop_off_route) * max(0.35, features.temp_jump), 4),
        "delay": round(features.eta_growth * (1.0 - 0.35 * features.slope_up), 4),
    }
    ranked = sorted(scores, key=lambda k: scores[k], reverse=True)
    top_score = scores[ranked[0]]
    second_score = scores[ranked[1]]

    if top_score < min_signal:
        if features.slope_up >= 0.30 and features.reefer_abnormal < 0.20 and features.door_open < 0.20:
            return "unknown", scores
        return "uncertain", scores

    if (top_score - second_score) < mixed_delta and second_score >= min_signal:
        return "mixed", scores

    return ranked[0], scores

