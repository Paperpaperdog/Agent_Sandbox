"""Platform adapter interface for Scenario A (logical operations only)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Protocol, Tuple


Range = Tuple[int, int]


@dataclass
class LogicalHandle:
    platform: str
    identity: str
    meta: Dict[str, Any]


@dataclass
class JobHandle:
    job_id: str
    start_step: int
    end_step: int


class PlatformAdapter(Protocol):
    name: str

    def acquire(self, config: Mapping[str, Any]) -> LogicalHandle: ...

    def execute_range(self, handle: LogicalHandle, start_step: int, end_step: int) -> JobHandle: ...

    def status(self, handle: LogicalHandle, job: JobHandle) -> Dict[str, Any]: ...

    def health(self, handle: LogicalHandle) -> Dict[str, Any]: ...

    def read_workspace(self, handle: LogicalHandle) -> Mapping[str, str]: ...

    def release(self, handle: LogicalHandle) -> None: ...
