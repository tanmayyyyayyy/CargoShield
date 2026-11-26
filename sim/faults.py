"""Seeded fault injector definitions for CargoShield ground-truth simulation."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class FaultProfile:
    """Composed fault profile applied during a simulation run."""

    labels: tuple[str, ...] = ()
    compressor_drift_per_min: float = 0.0
    compressor_start_min: float = 8.0
    door_start_min: float | None = None
    door_duration_min: float = 0.0
    door_off_route: bool = False
    traffic_multiplier: float = 1.0
    traffic_start_min: float = 6.0
    dropout_start_min: float | None = None
    dropout_duration_min: float = 0.0
    unknown_heat_c_per_min: float = 0.0
    unknown_start_min: float = 10.0

    @property
    def primary_cause(self) -> str:
        active = [lbl for lbl in self.labels if lbl != "healthy"]
        if not active:
            return "healthy"
        if len(active) > 1:
            return "mixed"
        return active[0]


def compressor_drift(rate: float = 0.032, start_min: float = 8.0) -> FaultProfile:
    """Cooling power decays per minute starting at start_min."""
    if rate <= 0:
        raise ValueError("drift rate must be positive")
    return FaultProfile(
        labels=("compressor",),
        compressor_drift_per_min=float(rate),
        compressor_start_min=float(start_min),
    )


def door_event(start: float = 12.0, duration: float = 4.0, off_route: bool = True) -> FaultProfile:
    """Unscheduled stop with cargo door open."""
    if duration <= 0:
        raise ValueError("door event duration must be positive")
    return FaultProfile(
        labels=("door",),
        door_start_min=float(start),
        door_duration_min=float(duration),
        door_off_route=off_route,
    )


def traffic_jam(multiplier: float = 1.65, start_min: float = 6.0) -> FaultProfile:
    """Slows legs ahead and causes ETA growth."""
    if multiplier < 1.0:
        raise ValueError("traffic multiplier must be >= 1.0")
    return FaultProfile(
        labels=("delay",),
        traffic_multiplier=float(multiplier),
        traffic_start_min=float(start_min),
    )


def sensor_dropout(minutes: float = 8.0, start_min: float = 20.0) -> FaultProfile:
    """Stuck or missing temperature telemetry for specified minutes."""
    if minutes <= 0:
        raise ValueError("dropout minutes must be positive")
    return FaultProfile(
        labels=("dropout",),
        dropout_start_min=float(start_min),
        dropout_duration_min=float(minutes),
    )


def unknown_fault(heat_c_per_min: float = 0.135, start_min: float = 10.0) -> FaultProfile:
    """Unmodeled thermal ingress (e.g., insulation breach) with normal reefer telemetry."""
    if heat_c_per_min <= 0:
        raise ValueError("heat_c_per_min must be positive")
    return FaultProfile(
        labels=("unknown",),
        unknown_heat_c_per_min=float(heat_c_per_min),
        unknown_start_min=float(start_min),
    )


def overlap(*faults: FaultProfile) -> FaultProfile:
    """Combine multiple faults into a single overlapping fault scenario."""
    if not faults:
        return FaultProfile(labels=("healthy",))
    labels: list[str] = []
    comp_rate = 0.0
    comp_starts: list[float] = []
    door_start: float | None = None
    door_dur = 0.0
    door_off_route = False
    traffic_mult = 1.0
    traffic_starts: list[float] = []
    drop_start: float | None = None
    drop_dur = 0.0
    unk_heat = 0.0
    unk_starts: list[float] = []

    for f in faults:
        for lbl in f.labels:
            if lbl not in labels and lbl != "healthy":
                labels.append(lbl)
        if f.compressor_drift_per_min > 0:
            comp_rate += f.compressor_drift_per_min
            comp_starts.append(f.compressor_start_min)
        if f.door_start_min is not None:
            door_start = f.door_start_min if door_start is None else min(door_start, f.door_start_min)
            door_dur = max(door_dur, f.door_duration_min)
            door_off_route = door_off_route or f.door_off_route
        if f.traffic_multiplier > 1.0:
            traffic_mult = max(traffic_mult, f.traffic_multiplier)
            traffic_starts.append(f.traffic_start_min)
        if f.dropout_start_min is not None:
            drop_start = f.dropout_start_min if drop_start is None else min(drop_start, f.dropout_start_min)
            drop_dur = max(drop_dur, f.dropout_duration_min)
        if f.unknown_heat_c_per_min > 0:
            unk_heat += f.unknown_heat_c_per_min
            unk_starts.append(f.unknown_start_min)

    return FaultProfile(
        labels=tuple(labels) if labels else ("healthy",),
        compressor_drift_per_min=comp_rate,
        compressor_start_min=min(comp_starts) if comp_starts else 8.0,
        door_start_min=door_start,
        door_duration_min=door_dur,
        door_off_route=door_off_route,
        traffic_multiplier=traffic_mult,
        traffic_start_min=min(traffic_starts) if traffic_starts else 6.0,
        dropout_start_min=drop_start,
        dropout_duration_min=drop_dur,
        unknown_heat_c_per_min=unk_heat,
        unknown_start_min=min(unk_starts) if unk_starts else 10.0,
    )

