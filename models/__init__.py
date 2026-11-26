"""Pure deterministic models for CargoShield R-T-E-P, cause attribution, and routing."""
from models.cause import CauseFeatures, attribute, extract_cause_features
from models.config import (
    CARGO_CLASSES,
    DEFAULT_EXPOSURE_CFG,
    PARAMS_VERSION,
    STATUS_THRESHOLDS,
    get_cargo_exposure_cfg,
)
from models.eta import p_arrival_after_loss
from models.exposure import rate_pct_per_min, update_budget
from models.plan import DropSpec, best_plan
from models.status import classify
from models.ttl import fit_slope, time_to_loss, ttl_band

__all__ = [
    "CARGO_CLASSES",
    "CauseFeatures",
    "DEFAULT_EXPOSURE_CFG",
    "DropSpec",
    "PARAMS_VERSION",
    "STATUS_THRESHOLDS",
    "attribute",
    "best_plan",
    "classify",
    "extract_cause_features",
    "fit_slope",
    "get_cargo_exposure_cfg",
    "p_arrival_after_loss",
    "rate_pct_per_min",
    "time_to_loss",
    "ttl_band",
    "update_budget",
]

