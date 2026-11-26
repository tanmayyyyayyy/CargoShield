"""Compatibility re-export module for CargoShield pure estimators."""
from models.cause import CauseFeatures, attribute, extract_cause_features
from models.eta import p_arrival_after_loss
from models.exposure import rate_pct_per_min, update_budget
from models.plan import DropSpec, best_plan
from models.status import classify as status
from models.ttl import fit_slope, time_to_loss, ttl_band

fit_trend = fit_slope

__all__ = [
    "CauseFeatures",
    "DropSpec",
    "attribute",
    "best_plan",
    "extract_cause_features",
    "fit_slope",
    "fit_trend",
    "p_arrival_after_loss",
    "rate_pct_per_min",
    "status",
    "time_to_loss",
    "ttl_band",
    "update_budget",
]
