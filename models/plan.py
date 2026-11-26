"""Deterministic multi-drop route and intervention optimizer."""
from __future__ import annotations

import itertools
from dataclasses import dataclass
from typing import Any

from models.eta import p_arrival_after_loss


@dataclass(frozen=True)
class DropSpec:
    """Consignment stop metadata used in route plan enumeration."""

    consignment_id: str
    drop_id: str
    value_inr: float
    base_eta_min: float
    ttl_min: float | None
    window_end_min: float
    window_penalty_inr_per_min: float = 800.0
    leg_offset_min: float = 17.0


def _evaluate_sequence(
    sequence: tuple[DropSpec, ...],
    delay_penalty_min: float,
    sigma_fraction: float,
    fixed_sigma_min: float | None,
    cold_store_first: bool = False,
    cold_store_eta_min: float = 20.0,
    cold_store_cost_inr: float = 38000.0,
    backup_dispatch: bool = False,
    backup_eta_min: float = 24.0,
    backup_cost_inr: float = 68000.0,
) -> float:
    total = 0.0
    for pos, drop in enumerate(sequence):
        if cold_store_first:
            # Diverting to cold store CS1 stabilizes remaining cargo after cold_store_eta_min.
            eta_i = cold_store_eta_min + pos * 16.0
            eff_ttl = drop.ttl_min + 180.0 if drop.ttl_min is not None else None
        elif backup_dispatch:
            # Dispatching backup van relieves thermal risk for drops served after rendezvous.
            eta_i = drop.base_eta_min + pos * drop.leg_offset_min + delay_penalty_min * 0.5
            eff_ttl = (
                drop.ttl_min + 210.0
                if (drop.ttl_min is not None and drop.ttl_min > backup_eta_min)
                else drop.ttl_min
            )
        else:
            eta_i = drop.base_eta_min + pos * drop.leg_offset_min + delay_penalty_min
            eff_ttl = drop.ttl_min

        sigma_i = fixed_sigma_min if fixed_sigma_min is not None else max(1.0, sigma_fraction * eta_i)
        risk_i = p_arrival_after_loss(eta_i, sigma_i, eff_ttl)
        late_min = max(0.0, eta_i - drop.window_end_min)
        total += drop.value_inr * risk_i + late_min * drop.window_penalty_inr_per_min

    if cold_store_first:
        total += cold_store_cost_inr
    elif backup_dispatch:
        total += backup_cost_inr
    return float(round(total))


def best_plan(
    drops: list[DropSpec],
    delay_penalty_min: float = 0.0,
    sigma_fraction: float = 0.15,
    fixed_sigma_min: float | None = None,
    cold_store_eta_min: float = 20.0,
    cold_store_cost_inr: float = 38000.0,
    backup_eta_min: float = 24.0,
    backup_cost_inr: float = 68000.0,
) -> list[dict[str, Any]]:
    """Enumerate all drop permutations (up to 6 drops = 720 max) plus cold-store & backup candidates.

    Always includes the current route order as a candidate, guaranteeing:
        best_plan[0]["modeled_objective_inr"] <= current_plan["modeled_objective_inr"]
    """
    if not drops:
        return []
    if len(drops) > 6:
        raise ValueError("exact permutation enumerator supports at most 6 drops")

    current_ids = tuple(d.drop_id for d in drops)
    candidates: list[dict[str, Any]] = []

    for seq in itertools.permutations(drops):
        seq_ids = tuple(d.drop_id for d in seq)
        is_current = seq_ids == current_ids
        obj = _evaluate_sequence(
            seq,
            delay_penalty_min=delay_penalty_min,
            sigma_fraction=sigma_fraction,
            fixed_sigma_min=fixed_sigma_min,
        )
        candidates.append(
            {
                "key": ("REORDER", seq_ids),
                "action": "REORDER",
                "drops": [f"Drop {d.drop_id.replace('D-', '')}" for d in seq],
                "drop_ids": list(seq_ids),
                "modeled_objective_inr": obj,
                "current": is_current,
            }
        )

    # Sort permutation candidates to pick the best reorder sequence for intervention comparisons
    candidates.sort(key=lambda c: (c["modeled_objective_inr"], 0 if c["current"] else 1))
    best_reorder_seq = tuple(
        next(d for d in drops if d.drop_id == did) for did in candidates[0]["drop_ids"]
    )

    cs_obj = _evaluate_sequence(
        best_reorder_seq,
        delay_penalty_min=delay_penalty_min,
        sigma_fraction=sigma_fraction,
        fixed_sigma_min=fixed_sigma_min,
        cold_store_first=True,
        cold_store_eta_min=cold_store_eta_min,
        cold_store_cost_inr=cold_store_cost_inr,
    )
    candidates.append(
        {
            "key": ("DIVERT_COLD_STORE", tuple(d.drop_id for d in best_reorder_seq)),
            "action": "DIVERT_COLD_STORE",
            "drops": ["Cold Store CS1"]
            + [f"Drop {d.drop_id.replace('D-', '')}" for d in best_reorder_seq],
            "drop_ids": ["CS1"] + [d.drop_id for d in best_reorder_seq],
            "modeled_objective_inr": cs_obj,
            "current": False,
        }
    )

    bv_obj = _evaluate_sequence(
        best_reorder_seq,
        delay_penalty_min=delay_penalty_min,
        sigma_fraction=sigma_fraction,
        fixed_sigma_min=fixed_sigma_min,
        backup_dispatch=True,
        backup_eta_min=backup_eta_min,
        backup_cost_inr=backup_cost_inr,
    )
    candidates.append(
        {
            "key": ("DISPATCH_BACKUP", tuple(d.drop_id for d in best_reorder_seq)),
            "action": "DISPATCH_BACKUP",
            "drops": ["Backup Van"]
            + [f"Drop {d.drop_id.replace('D-', '')}" for d in best_reorder_seq],
            "drop_ids": ["BACKUP"] + [d.drop_id for d in best_reorder_seq],
            "modeled_objective_inr": bv_obj,
            "current": False,
        }
    )

    # Sort all candidates; break ties in favor of current route so we never recommend needless churn.
    candidates.sort(key=lambda c: (c["modeled_objective_inr"], 0 if c["current"] else 1))
    best_key = candidates[0]["key"]

    formatted: list[dict[str, Any]] = []
    alt_num = 1
    for cand in candidates:
        is_best = cand["key"] == best_key
        is_current = cand["current"]
        if is_current:
            name = "Current order"
        elif is_best and cand["action"] == "DIVERT_COLD_STORE":
            name = "Cold-store diversion (best)"
        elif is_best and cand["action"] == "DISPATCH_BACKUP":
            name = "Backup vehicle dispatch (best)"
        elif is_best:
            name = "Recommended reorder"
        elif cand["action"] == "DIVERT_COLD_STORE":
            name = "Cold-store diversion"
        elif cand["action"] == "DISPATCH_BACKUP":
            name = "Backup vehicle dispatch"
        else:
            name = f"Alternative {alt_num}"
            alt_num += 1

        formatted.append(
            {
                "name": name,
                "action": cand["action"],
                "drops": cand["drops"],
                "modeled_objective_inr": cand["modeled_objective_inr"],
                "current": is_current,
                "recommended": is_best,
            }
        )
    return formatted

