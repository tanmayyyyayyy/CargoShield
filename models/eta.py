"""ETA tail-risk pure function."""
from __future__ import annotations

from statistics import NormalDist


def p_arrival_after_loss(
    eta_min: float,
    sigma_min: float,
    ttl_min: float | None,
) -> float:
    """Compute modeled risk that arrival occurs after projected thermal budget exhaustion.

    This is NOT a validated probability of cargo spoilage.
    """
    if sigma_min < 0.0:
        raise ValueError("sigma_min cannot be negative")
    if ttl_min is None:
        return 0.0
    if sigma_min == 0.0:
        return 1.0 if eta_min > ttl_min else 0.0
    return float(max(0.0, min(1.0, 1.0 - NormalDist(mu=eta_min, sigma=sigma_min).cdf(ttl_min))))

