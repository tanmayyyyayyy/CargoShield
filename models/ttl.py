"""Trend slope fitting and projected time-to-loss (TTL) pure functions."""
from __future__ import annotations

from math import sqrt
from typing import Any

from models.exposure import update_budget


def fit_slope(samples: list[dict[str, Any]], window_min: float = 10.0) -> dict[str, Any]:
    """Fit least-squares temperature slope (°C/min) over the last window_min minutes.

    Ignores samples while door_open is True or valid is False.
    Requires at least 4 valid samples; otherwise flags LOW CONFIDENCE.
    """
    if window_min <= 0:
        raise ValueError("window_min must be positive")
    points = [
        (float(s["minute"]), float(s["temperature_c"]))
        for s in samples
        if not s.get("door_open", False) and s.get("valid", True)
    ]
    if points:
        newest = max(t for t, _ in points)
        points = [(t, v) for t, v in points if newest - t <= window_min]
        door_times = [
            float(s["minute"])
            for s in samples
            if s.get("door_open", False) and (newest - float(s["minute"])) <= window_min
        ]
        if door_times:
            last_door_t = max(door_times)
            pre_door = [(t, v) for t, v in points if t < last_door_t]
            post_door = [(t, v) for t, v in points if t > last_door_t]
            if len(post_door) >= 4:
                points = post_door
            elif pre_door and post_door and abs(post_door[0][1] - pre_door[-1][1]) > 0.35:
                # Immediately after a door jump, avoid mistaking the step offset for warming drift
                return {
                    "slope_c_per_min": 0.0,
                    "stderr_c_per_min": 0.0,
                    "valid_count": len(points),
                    "confidence": "normal" if len(points) >= 4 else "LOW CONFIDENCE",
                }

    n = len(points)
    if n < 4:
        return {
            "slope_c_per_min": 0.0,
            "stderr_c_per_min": 0.0,
            "valid_count": n,
            "confidence": "LOW CONFIDENCE",
        }

    mean_t = sum(t for t, _ in points) / n
    mean_v = sum(v for _, v in points) / n
    denom = sum((t - mean_t) ** 2 for t, _ in points)
    if denom <= 1e-12:
        return {
            "slope_c_per_min": 0.0,
            "stderr_c_per_min": 0.0,
            "valid_count": n,
            "confidence": "LOW CONFIDENCE",
        }

    slope = sum((t - mean_t) * (v - mean_v) for t, v in points) / denom
    residual = sum((v - (mean_v + slope * (t - mean_t))) ** 2 for t, v in points)
    stderr = sqrt(max(0.0, residual) / (n - 2) / denom) if n > 2 else 0.0
    return {
        "slope_c_per_min": float(slope),
        "stderr_c_per_min": float(stderr),
        "valid_count": n,
        "confidence": "normal",
    }


def time_to_loss(
    budget_pct: float,
    temp_c: float,
    slope_c_per_min: float,
    cfg: dict[str, float],
    horizon_min: float = 240.0,
    dt_min: float = 0.25,
) -> float | None:
    """Project temperature trajectory forward and integrate exposure in minutes."""
    if dt_min <= 0.0 or horizon_min <= 0.0:
        raise ValueError("dt_min and horizon_min must be positive")
    if budget_pct <= 0.0:
        return 0.0

    remaining = min(100.0, float(budget_pct))
    elapsed_min = 0.0
    while elapsed_min < horizon_min:
        step = min(dt_min, horizon_min - elapsed_min)
        projected_temp = temp_c + slope_c_per_min * elapsed_min
        remaining = update_budget(remaining, projected_temp, step, cfg)
        if remaining <= 0.0:
            return float(elapsed_min + step)
        elapsed_min += step
    return None


def ttl_band(
    budget_pct: float,
    temp_c: float,
    slope_c_per_min: float,
    stderr_c_per_min: float,
    cfg: dict[str, float],
    horizon_min: float = 240.0,
    dt_min: float = 0.25,
) -> list[float] | None:
    """Compute TTL uncertainty band at slope +/- 1 standard error."""
    low_ttl = time_to_loss(
        budget_pct,
        temp_c,
        slope_c_per_min + stderr_c_per_min,
        cfg,
        horizon_min=horizon_min,
        dt_min=dt_min,
    )
    high_ttl = time_to_loss(
        budget_pct,
        temp_c,
        slope_c_per_min - stderr_c_per_min,
        cfg,
        horizon_min=horizon_min,
        dt_min=dt_min,
    )
    candidates = [x for x in (low_ttl, high_ttl) if x is not None]
    if not candidates:
        return None
    lo = min(candidates)
    hi = max(candidates) if len(candidates) == 2 else horizon_min
    return [round(lo, 1), round(hi, 1)]

