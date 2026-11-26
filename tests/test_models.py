"""Unit and Hypothesis property tests for all pure functions in /models."""
from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from models.cause import CauseFeatures, attribute
from models.config import DEFAULT_EXPOSURE_CFG, get_cargo_exposure_cfg
from models.eta import p_arrival_after_loss
from models.exposure import rate_pct_per_min, update_budget
from models.plan import DropSpec, best_plan
from models.status import classify
from models.ttl import fit_slope, time_to_loss, ttl_band


def test_rate_burns_on_both_sides_of_safe_range() -> None:
    lo, hi, base, q10 = 2.0, 8.0, 0.65, 2.2
    in_range = rate_pct_per_min(5.0, lo, hi, base, q10)
    too_hot = rate_pct_per_min(14.0, lo, hi, base, q10)
    too_cold = rate_pct_per_min(-4.0, lo, hi, base, q10)
    assert in_range == pytest.approx(base)
    assert too_hot > in_range
    assert too_cold > in_range
    assert too_hot == pytest.approx(too_cold)


@given(
    budget=st.floats(min_value=0.0, max_value=100.0, allow_nan=False),
    temp=st.floats(min_value=-30.0, max_value=50.0, allow_nan=False),
    dt=st.floats(min_value=0.0, max_value=30.0, allow_nan=False),
)
def test_budget_never_increases_and_floors_at_zero(budget: float, temp: float, dt: float) -> None:
    nxt = update_budget(budget, temp, dt, DEFAULT_EXPOSURE_CFG)
    assert 0.0 <= nxt <= budget


def test_flat_in_range_trace_survives_or_steady() -> None:
    cfg = get_cargo_exposure_cfg("vaccine")
    # With 100% budget and 0 slope inside safe range (rate=0.65%/min), TTL ~154m.
    # If base rate is 0.2%/min, flat in-range trace survives 240m horizon -> None.
    low_base = {**cfg, "base_pct_per_min": 0.2}
    assert time_to_loss(100.0, 5.0, 0.0, low_base, horizon_min=240.0, dt_min=0.5) is None


def test_rising_trace_shrinks_ttl_as_slope_grows() -> None:
    cfg = get_cargo_exposure_cfg("vaccine")
    ttl_slow = time_to_loss(60.0, 5.0, 0.05, cfg, horizon_min=240.0, dt_min=0.25)
    ttl_fast = time_to_loss(60.0, 5.0, 0.20, cfg, horizon_min=240.0, dt_min=0.25)
    assert ttl_slow is not None and ttl_fast is not None
    assert ttl_fast < ttl_slow


def test_fit_slope_ignores_door_open_and_flags_dropout() -> None:
    samples = [
        {"minute": 0, "temperature_c": 5.0, "door_open": False, "valid": True},
        {"minute": 1, "temperature_c": 5.1, "door_open": False, "valid": True},
        {"minute": 2, "temperature_c": 11.0, "door_open": True, "valid": True},
        {"minute": 3, "temperature_c": 5.3, "door_open": False, "valid": True},
        {"minute": 4, "temperature_c": 5.4, "door_open": False, "valid": True},
    ]
    res = fit_slope(samples, window_min=10.0)
    assert res["valid_count"] == 4
    assert res["confidence"] == "normal"
    assert res["slope_c_per_min"] == pytest.approx(0.1, abs=1e-6)

    # Fewer than 4 valid samples -> LOW CONFIDENCE
    dropout_res = fit_slope(samples[:2], window_min=10.0)
    assert dropout_res["confidence"] == "LOW CONFIDENCE"
    assert dropout_res["slope_c_per_min"] == 0.0


def test_ttl_band_orders_bounds() -> None:
    band = ttl_band(50.0, 6.5, 0.12, 0.02, DEFAULT_EXPOSURE_CFG)
    assert band is not None
    assert band[0] <= band[1]


def test_p_arrival_after_loss_edge_cases() -> None:
    assert p_arrival_after_loss(50.0, 5.0, None) == 0.0
    assert p_arrival_after_loss(50.0, 0.0, 40.0) == 1.0
    assert p_arrival_after_loss(40.0, 0.0, 50.0) == 0.0
    with pytest.raises(ValueError):
        p_arrival_after_loss(40.0, -1.0, 30.0)


@given(
    ttl_a=st.floats(min_value=10.0, max_value=180.0, allow_nan=False),
    ttl_b=st.floats(min_value=10.0, max_value=180.0, allow_nan=False),
    delay=st.floats(min_value=0.0, max_value=50.0, allow_nan=False),
)
@settings(max_examples=40)
def test_best_plan_never_worse_than_current_order(ttl_a: float, ttl_b: float, delay: float) -> None:
    drops = [
        DropSpec("C-1", "D-A", 200000.0, 25.0, ttl_a, 60.0),
        DropSpec("C-2", "D-B", 450000.0, 25.0, ttl_b, 80.0),
        DropSpec("C-3", "D-C", 150000.0, 25.0, 120.0, 100.0),
    ]
    plans = best_plan(drops, delay_penalty_min=delay)
    current = next(p for p in plans if p["current"])
    best = plans[0]
    assert best["recommended"] is True
    assert best["modeled_objective_inr"] <= current["modeled_objective_inr"]


def test_status_and_cause_attribution() -> None:
    assert classify(0.01, 90.0, 30.0, "normal") == "SAFE"
    assert classify(0.15, 45.0, 35.0, "normal") == "AT RISK"
    assert classify(0.65, 30.0, 50.0, "normal") == "ACTION REQUIRED"
    assert classify(0.01, 90.0, 30.0, "LOW CONFIDENCE") == "LOW CONFIDENCE"

    label_comp, _ = attribute(CauseFeatures(0.9, 0.9, 0.0, 0.0, 0.1, 0.1))
    assert label_comp == "compressor"

    label_door, _ = attribute(CauseFeatures(0.2, 0.0, 1.0, 1.0, 0.9, 0.0))
    assert label_door == "door"

    label_delay, _ = attribute(CauseFeatures(0.05, 0.0, 0.0, 0.0, 0.0, 0.9))
    assert label_delay == "delay"

    label_mixed, _ = attribute(CauseFeatures(0.8, 0.85, 0.0, 0.0, 0.0, 0.95))
    assert label_mixed == "mixed"

    label_unk, _ = attribute(CauseFeatures(0.7, 0.0, 0.0, 0.0, 0.2, 0.0))
    assert label_unk == "unknown"


@given(
    delta=st.floats(min_value=0.0, max_value=20.0, allow_nan=False),
)
def test_rate_symmetric_around_safe_bounds(delta: float) -> None:
    lo, hi, base, q10 = 2.0, 8.0, 0.65, 2.2
    above = rate_pct_per_min(hi + delta, lo, hi, base, q10)
    below = rate_pct_per_min(lo - delta, lo, hi, base, q10)
    assert above == pytest.approx(below)


def test_plan_intervention_and_guards() -> None:
    # When all drops have tight TTL (12 min) vs late ETA (35+ min), cold-store diversion beats reorder.
    tight_drops = [
        DropSpec("C-1", "D-A", 400000.0, 35.0, 12.0, 60.0),
        DropSpec("C-2", "D-B", 480000.0, 35.0, 12.0, 80.0),
        DropSpec("C-3", "D-C", 360000.0, 35.0, 12.0, 100.0),
    ]
    plans = best_plan(tight_drops, delay_penalty_min=10.0)
    assert plans[0]["action"] in ("DIVERT_COLD_STORE", "DISPATCH_BACKUP")
    current = next(p for p in plans if p["current"])
    assert plans[0]["modeled_objective_inr"] <= current["modeled_objective_inr"]

    with pytest.raises(ValueError):
        best_plan(tight_drops * 3)  # > 6 drops

    with pytest.raises(ValueError):
        update_budget(50.0, 5.0, -1.0, DEFAULT_EXPOSURE_CFG)

    # Negative slope (mild active cooling staying inside safe band) keeps trace alive over horizon
    low_base = {**DEFAULT_EXPOSURE_CFG, "base_pct_per_min": 0.2}
    assert time_to_loss(80.0, 7.0, -0.015, low_base, horizon_min=240.0, dt_min=0.5) is None

