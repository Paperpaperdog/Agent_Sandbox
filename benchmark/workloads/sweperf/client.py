#!/usr/bin/env python3
"""Minimal SWE-perf replay HTTP client helpers.

Used after a container/Pod exposes the pinned replay server. This module does
not start workloads or invent traces.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional


def _request(method: str, url: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = resp.read().decode("utf-8")
        return json.loads(body) if body else {}


def health(base_url: str) -> Dict[str, Any]:
    """Prefer /health; fall back to /status (both are valid on pinned replay.py)."""
    base = base_url.rstrip("/") + "/"
    last_exc: Optional[Exception] = None
    for path in ("health", "status"):
        try:
            return _request("GET", urllib.parse.urljoin(base, path))
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
    assert last_exc is not None
    raise last_exc


def execute_range(base_url: str, start_step: int, end_step: int) -> Dict[str, Any]:
    return _request(
        "POST",
        urllib.parse.urljoin(base_url.rstrip("/") + "/", "execute"),
        {"start_step": start_step, "end_step": end_step},
    )


def wait_job(
    base_url: str,
    job_id: str,
    poll_s: float = 0.1,
    timeout_s: float = 3600.0,
) -> Dict[str, Any]:
    deadline = time.time() + timeout_s
    status_url = urllib.parse.urljoin(base_url.rstrip("/") + "/", "status")
    while True:
        try:
            data = _request("GET", f"{status_url}?job_id={urllib.parse.quote(job_id)}")
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"status poll failed for {job_id}: {exc}") from exc
        if data.get("status") in {"COMPLETED", "FAILED"}:
            return data
        if time.time() >= deadline:
            raise TimeoutError(f"job {job_id} still {data.get('status')} after {timeout_s}s")
        time.sleep(poll_s)


SCENARIO_A_RANGES = ((1, 4), (5, 8), (9, 12), (13, 15))
