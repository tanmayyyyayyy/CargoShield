"""Telemetry normalizer, unit converter, deduplicator, and DLQ router."""
from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError

from pipeline.bus import LocalTopicBus
from pipeline.contracts import DeadLetterEvent, NormalizedTelemetryEvent


class TelemetryNormalizer:
    """Validates raw events from telemetry.raw, fixes units, dedupes, and routes bad events to DLQ."""

    def __init__(self, max_dedupe_keys: int = 50_000) -> None:
        self._seen: set[tuple[str, str, str]] = set()
        self._order: deque[tuple[str, str, str]] = deque()
        self._max_dedupe_keys = max_dedupe_keys
        self.dlq_count = 0
        self.dedupe_count = 0
        self.valid_count = 0

    @staticmethod
    def _coerce_units(raw: dict[str, Any]) -> dict[str, Any]:
        ev = dict(raw)
        if "cargo_temp_c" not in ev and "cargo_temp_f" in ev:
            ev["cargo_temp_c"] = round((float(ev.pop("cargo_temp_f")) - 32.0) * 5.0 / 9.0, 3)
        if "speed_kmph" not in ev and "speed_mph" in ev:
            ev["speed_kmph"] = round(float(ev.pop("speed_mph")) * 1.60934, 2)
        if "ingest_time" not in ev:
            ev["ingest_time"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        if "source" not in ev:
            ev["source"] = {"cargo_temp_c": "simulated"}
        return ev

    def process_event(
        self,
        raw: dict[str, Any],
        bus: LocalTopicBus | Any | None = None,
        norm_topic: str = "telemetry.norm",
        dlq_topic: str = "telemetry.dlq",
    ) -> NormalizedTelemetryEvent | DeadLetterEvent:
        """Validate and normalize one raw telemetry payload."""
        vid = str(raw.get("vehicle_id", "UNKNOWN") or "UNKNOWN")
        try:
            coerced = self._coerce_units(raw)
            norm = NormalizedTelemetryEvent.model_validate(coerced)
        except (ValidationError, ValueError, TypeError) as exc:
            self.dlq_count += 1
            dlq = DeadLetterEvent(
                vehicle_id=vid,
                reason=str(exc).splitlines()[0][:240],
                raw_payload=raw,
                rejected_at=datetime.now(timezone.utc),
            )
            if bus is not None:
                bus.publish(dlq_topic, vid, dlq.model_dump(mode="json"))
            return dlq

        dedupe_key = (
            norm.vehicle_id,
            norm.consignment_id,
            norm.event_time.isoformat(),
        )
        if dedupe_key in self._seen:
            self.dedupe_count += 1
            return norm

        self._seen.add(dedupe_key)
        self._order.append(dedupe_key)
        if len(self._order) > self._max_dedupe_keys:
            oldest = self._order.popleft()
            self._seen.discard(oldest)

        self.valid_count += 1
        if bus is not None:
            bus.publish(norm_topic, norm.vehicle_id, norm.model_dump(mode="json"))
        return norm

    def drain_bus(self, bus: LocalTopicBus | Any, group: str = "normalizer") -> int:
        """Consume all pending telemetry.raw records and route them."""
        processed = 0
        for msg in bus.consume_all_pending("telemetry.raw", group=group):
            self.process_event(msg["payload"], bus=bus)
            processed += 1
        return processed


if __name__ == "__main__":
    import time
    from pipeline.bus import create_bus

    bus = create_bus(persistent=True)
    worker = TelemetryNormalizer()
    print("CargoShield TelemetryNormalizer worker listening on telemetry.raw...")
    while True:
        worker.drain_bus(bus)
        time.sleep(0.25)

