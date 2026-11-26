"""Thermal exposure rate and budget update pure functions."""
from __future__ import annotations


def rate_pct_per_min(
    temp_c: float,
    lo_c: float,
    hi_c: float,
    base_pct_per_min: float,
    q10: float,
) -> float:
    """Return exposure burn rate (%/min) on both sides of the configured safe band."""
    if lo_c > hi_c or base_pct_per_min < 0.0 or q10 <= 0.0:
        raise ValueError("invalid exposure configuration")
    distance_c = max(0.0, temp_c - hi_c, lo_c - temp_c)
    return float(base_pct_per_min * (q10 ** (distance_c / 10.0)))


def update_budget(
    budget_pct: float,
    temp_c: float,
    dt_min: float,
    cfg: dict[str, float],
) -> float:
    """Decrement remaining exposure budget; never increases and floors at 0.0%."""
    if dt_min < 0.0:
        raise ValueError("dt_min cannot be negative")
    clamped_budget = min(100.0, max(0.0, budget_pct))
    burn = rate_pct_per_min(
        temp_c=temp_c,
        lo_c=cfg["lo_c"],
        hi_c=cfg["hi_c"],
        base_pct_per_min=cfg["base_pct_per_min"],
        q10=cfg["q10"],
    ) * dt_min
    return max(0.0, clamped_budget - burn)

