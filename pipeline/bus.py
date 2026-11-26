"""Partitioned topic bus supporting Kafka-compatible, local JSONL, and in-memory modes."""
from __future__ import annotations

import json
import os
import threading
import zlib
from collections import defaultdict
from pathlib import Path
from typing import Any


def partition_for_key(key: str, num_partitions: int) -> int:
    """Deterministic partition assignment keyed by vehicle_id."""
    if num_partitions <= 1:
        return 0
    return zlib.crc32(key.encode("utf-8")) % num_partitions


TOPIC_PARTITIONS: dict[str, int] = {
    "telemetry.raw": 3,
    "telemetry.norm": 3,
    "telemetry.dlq": 1,
    "processor.state": 3,
    "decisions": 3,
    "fleet.dispatch": 3,
    "sim.control": 1,
    "explanations": 1,
}


class LocalTopicBus:
    """Thread-safe, partition-ordered topic bus (in-memory or JSONL-persisted)."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = base_dir
        self._lock = threading.Lock()
        self._records: dict[str, dict[int, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
        self._offsets: dict[tuple[str, str, int], int] = defaultdict(int)
        if self.base_dir is not None:
            self.base_dir.mkdir(parents=True, exist_ok=True)
            self._load_existing()

    def _topic_dir(self, topic: str) -> Path:
        assert self.base_dir is not None
        d = self.base_dir / topic
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _load_existing(self) -> None:
        assert self.base_dir is not None
        for topic_path in self.base_dir.iterdir():
            if not topic_path.is_dir():
                continue
            topic = topic_path.name
            for p_file in sorted(topic_path.glob("p*.jsonl")):
                part = int(p_file.stem[1:])
                for line in p_file.read_text().splitlines():
                    if line.strip():
                        self._records[topic][part].append(json.loads(line))

    def publish(self, topic: str, key: str, payload: dict[str, Any], num_partitions: int | None = None) -> int:
        n_parts = num_partitions or TOPIC_PARTITIONS.get(topic, 1)
        part = partition_for_key(key, n_parts)
        envelope = {"key": key, "partition": part, "payload": payload}
        with self._lock:
            self._records[topic][part].append(envelope)
            if self.base_dir is not None:
                p_file = self._topic_dir(topic) / f"p{part}.jsonl"
                with p_file.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(envelope) + "\n")
            return len(self._records[topic][part]) - 1

    def poll(self, topic: str, group: str = "default", partition: int | None = None) -> list[dict[str, Any]]:
        """Read unconsumed messages for a consumer group without advancing until committed."""
        with self._lock:
            parts = [partition] if partition is not None else sorted(self._records[topic].keys())
            out: list[dict[str, Any]] = []
            for p in parts:
                offset = self._offsets[(group, topic, p)]
                items = self._records[topic][p][offset:]
                for idx, item in enumerate(items):
                    out.append({"offset": offset + idx, **item})
            return out

    def commit(self, topic: str, group: str, partition: int, next_offset: int) -> None:
        with self._lock:
            self._offsets[(group, topic, partition)] = max(self._offsets[(group, topic, partition)], next_offset)

    def consume_all_pending(self, topic: str, group: str = "default") -> list[dict[str, Any]]:
        """Convenience poll + commit per partition."""
        with self._lock:
            out: list[dict[str, Any]] = []
            for p in sorted(self._records[topic].keys()):
                offset = self._offsets[(group, topic, p)]
                items = self._records[topic][p][offset:]
                if items:
                    self._offsets[(group, topic, p)] = offset + len(items)
                    out.extend(items)
            return out

    def count(self, topic: str) -> int:
        with self._lock:
            return sum(len(lst) for lst in self._records[topic].values())

    def read_all(self, topic: str) -> list[dict[str, Any]]:
        """Read all records from offset 0 without mutating consumer offsets (for state recovery)."""
        with self._lock:
            out: list[dict[str, Any]] = []
            for p in sorted(self._records[topic].keys()):
                out.extend(self._records[topic][p])
            return out

    def recent(self, topic: str, limit: int = 5) -> list[dict[str, Any]]:
        with self._lock:
            merged: list[dict[str, Any]] = []
            for p, lst in self._records[topic].items():
                for item in lst[-limit:]:
                    merged.append({"partition": p, **item})
            return merged[-limit:]

    def topic_stats(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            stats: dict[str, dict[str, Any]] = {}
            for topic, n_parts in TOPIC_PARTITIONS.items():
                parts = self._records.get(topic, {})
                total = sum(len(lst) for lst in parts.values())
                stats[topic] = {
                    "partitions": n_parts,
                    "count": total,
                    "per_partition": {str(p): len(parts[p]) for p in sorted(parts)},
                }
            return stats


class KafkaTopicBus:
    """Generic Kafka-compatible adapter; it is not verified against event Condense."""

    def __init__(self) -> None:
        from kafka import KafkaConsumer, KafkaProducer

        servers = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092").split(",")
        proto = os.getenv("KAFKA_SECURITY_PROTOCOL", "PLAINTEXT")
        common: dict[str, Any] = {"bootstrap_servers": servers, "security_protocol": proto}
        if proto.startswith("SASL"):
            common["sasl_mechanism"] = os.getenv("KAFKA_SASL_MECHANISM", "SCRAM-SHA-256")
            common["sasl_plain_username"] = os.getenv("KAFKA_SASL_USERNAME", "")
            common["sasl_plain_password"] = os.getenv("KAFKA_SASL_PASSWORD", "")

        self._common = common
        self._producer = KafkaProducer(
            **common,
            key_serializer=lambda k: k.encode("utf-8"),
            value_serializer=lambda v: json.dumps(v).encode("utf-8"),
        )
        self._consumers: dict[tuple[str, str], KafkaConsumer] = {}

    def publish(self, topic: str, key: str, payload: dict[str, Any], num_partitions: int | None = None) -> int:
        fut = self._producer.send(topic, key=key, value=payload)
        meta = fut.get(timeout=5.0)
        return int(meta.offset)

    def consume_all_pending(self, topic: str, group: str = "default") -> list[dict[str, Any]]:
        from kafka import KafkaConsumer

        ckey = (topic, group)
        if ckey not in self._consumers:
            self._consumers[ckey] = KafkaConsumer(
                topic,
                group_id=group,
                auto_offset_reset="earliest",
                enable_auto_commit=True,
                value_deserializer=lambda b: json.loads(b.decode("utf-8")),
                key_deserializer=lambda b: b.decode("utf-8") if b else "",
                **self._common,
            )
        consumer = self._consumers[ckey]
        records = consumer.poll(timeout_ms=100, max_records=500)
        out: list[dict[str, Any]] = []
        for tp, msgs in records.items():
            for m in msgs:
                out.append({"key": m.key, "partition": tp.partition, "payload": m.value})
        return out


def create_bus(persistent: bool = True) -> LocalTopicBus | KafkaTopicBus:
    """Create the configured topic bus (local JSONL, in-memory, or Kafka-compatible)."""
    transport = os.getenv("CARGOSHIELD_TRANSPORT", "local").lower()
    if transport == "kafka":
        return KafkaTopicBus()
    if not persistent:
        return LocalTopicBus(base_dir=None)
    bus_dir = Path(os.getenv("CARGOSHIELD_BUS_DIR", ".runtime/topics"))
    return LocalTopicBus(base_dir=bus_dir)

