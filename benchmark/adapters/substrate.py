"""Agent Substrate adapter stub for Scenario A.

Live Actor create/exec/delete depends on a verified Substrate install and a
reachable Actor HTTP path. Until T2 validates deployment on a reservation, this
adapter fails closed with an actionable blocker.
"""

from __future__ import annotations

from typing import Any, Mapping

from benchmark.adapters.base import JobHandle, LogicalHandle


class SubstrateAdapter:
    name = "substrate"

    def __init__(self, **_: Any) -> None:
        self._blocker = (
            "Substrate adapter not live yet: need Ready cluster + pinned Substrate "
            "deploy (T2), Counter acceptance, then django-11099 ActorTemplate with "
            "digest-pinned or labeled mirror image."
        )

    def acquire(self, config: Mapping[str, Any]) -> LogicalHandle:
        raise RuntimeError(self._blocker)

    def execute_range(self, handle: LogicalHandle, start_step: int, end_step: int) -> JobHandle:
        raise RuntimeError(self._blocker)

    def status(self, handle: LogicalHandle, job: JobHandle) -> dict[str, Any]:
        raise RuntimeError(self._blocker)

    def health(self, handle: LogicalHandle) -> dict[str, Any]:
        raise RuntimeError(self._blocker)

    def read_workspace(self, handle: LogicalHandle) -> Mapping[str, str]:
        raise RuntimeError(self._blocker)

    def release(self, handle: LogicalHandle) -> None:
        return
