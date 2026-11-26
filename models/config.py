"""Cargo-class exposure parameters and status thresholds.

IMPORTANT PROVENANCE NOTE:
Every temperature bound, base rate, Q10 factor, INR valuation, and threshold
in this file is an ILLUSTRATIVE SIMULATION PARAMETER for software verification.
They are NOT validated clinical, pharmaceutical, or food shelf-life constants
and must NOT be interpreted as medical or financial guarantees.
"""
from __future__ import annotations

PARAMS_VERSION = "cfg-2026-11-26-b"

# Illustrative simulation parameters (rates in % remaining exposure budget per minute).
# At nominal safe temperatures (lo_c <= T <= hi_c), baseline wear is 0.12–0.15 %/min
# (>11 hours safe life), accelerating exponentially via Q10 outside [lo_c, hi_c].
CARGO_CLASSES: dict[str, dict[str, float | str]] = {
    "vaccine": {
        "lo_c": 2.0,
        "hi_c": 8.0,
        "base_pct_per_min": 0.21,
        "q10": 9.5,
        "note": "illustrative simulation parameter (not clinical stability data)",
    },
    "reagents": {
        "lo_c": 2.0,
        "hi_c": 8.0,
        "base_pct_per_min": 0.18,
        "q10": 8.5,
        "note": "illustrative simulation parameter (not clinical stability data)",
    },
    "insulin": {
        "lo_c": 2.0,
        "hi_c": 8.0,
        "base_pct_per_min": 0.20,
        "q10": 9.0,
        "note": "illustrative simulation parameter (not clinical stability data)",
    },
    "dairy": {
        "lo_c": 1.0,
        "hi_c": 6.0,
        "base_pct_per_min": 0.16,
        "q10": 7.5,
        "note": "illustrative simulation parameter (not food science data)",
    },
    "cultures": {
        "lo_c": 1.5,
        "hi_c": 6.5,
        "base_pct_per_min": 0.17,
        "q10": 8.0,
        "note": "illustrative simulation parameter (not food science data)",
    },
    "frozen": {
        "lo_c": -22.0,
        "hi_c": -15.0,
        "base_pct_per_min": 0.14,
        "q10": 6.5,
        "note": "illustrative simulation parameter (not food science data)",
    },
    "produce": {
        "lo_c": 4.0,
        "hi_c": 12.0,
        "base_pct_per_min": 0.12,
        "q10": 6.0,
        "note": "illustrative simulation parameter (not food science data)",
    },
}

DEFAULT_EXPOSURE_CFG: dict[str, float] = {
    "lo_c": 2.0,
    "hi_c": 8.0,
    "base_pct_per_min": 0.21,
    "q10": 9.5,
}

# Decision status thresholds (simulation parameters, shown explicitly on dashboard).
STATUS_THRESHOLDS: dict[str, float] = {
    "safe_max_risk": 0.05,
    "safe_min_margin_min": 20.0,
    "action_min_risk": 0.30,
    "stale_after_sec": 60.0,
    "min_valid_samples": 4.0,
    "eta_sigma_fraction": 0.15,
    "cause_mixed_delta": 0.20,
}


def get_cargo_exposure_cfg(cargo_class: str) -> dict[str, float]:
    """Return numeric exposure simulation parameters for a cargo class."""
    raw = CARGO_CLASSES.get(cargo_class.lower(), CARGO_CLASSES["vaccine"])
    return {
        "lo_c": float(raw["lo_c"]),
        "hi_c": float(raw["hi_c"]),
        "base_pct_per_min": float(raw["base_pct_per_min"]),
        "q10": float(raw["q10"]),
    }
