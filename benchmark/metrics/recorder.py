"""Structured event recorder for Scenario A runs."""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass
class RecordedEvent:
    seq: int
    name: str
    t_mono: float
    t_wall_utc: str
    payload: Dict[str, Any] = field(default_factory=dict)


class EventRecorder:
    """Append-only JSONL recorder with an in-memory index."""

    def __init__(self, run_dir: Path, clock: Optional[Any] = None) -> None:
        self.run_dir = Path(run_dir)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.run_dir / "events.jsonl"
        self.meta_path = self.run_dir / "run_meta.json"
        self.clock = clock or time.monotonic
        self.events: List[RecordedEvent] = []
        self._seq = 0

    def emit(self, name: str, **payload: Any) -> RecordedEvent:
        self._seq += 1
        event = RecordedEvent(
            seq=self._seq,
            name=name,
            t_mono=float(self.clock()),
            t_wall_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            payload=payload,
        )
        self.events.append(event)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(asdict(event), sort_keys=True) + "\n")
        return event

    def write_meta(self, **meta: Any) -> None:
        payload = {"updated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **meta}
        self.meta_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    def counts(self) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for event in self.events:
            out[event.name] = out.get(event.name, 0) + 1
        return out
