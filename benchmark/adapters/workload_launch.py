"""Shared workload launch helpers for Scenario A adapters.

Status-API derivative images use ENTRYPOINT ``python3 /status_api_shim.py`` with
CMD ``/trace.json``. Historical Path C / cleaned-trace images use
``python3 /replay.py /trace.json``. Adapters must not hard-code ``/replay.py``
for the GHCR status-API campaign, or strict exit_code/completed_step fields are
never exposed.
"""

from __future__ import annotations

from typing import Any, List, Mapping, MutableMapping, Optional, Sequence, Tuple

HISTORICAL_REPLAY_COMMAND: List[str] = ["python3", "/replay.py", "/trace.json"]
STATUS_API_SHIM_COMMAND: List[str] = ["python3", "/status_api_shim.py", "/trace.json"]

# Published GHCR status-API derivative digest (not digest-equivalent to AR pin).
GHCR_STATUS_API_DIGEST = (
    "6103c724feecbed5877c3a16637280b2c128f8fbe7be137361af4ae846b1377b"
)
GHCR_STATUS_API_IMAGE = (
    f"ghcr.io/natynaro/sweperf-django-11099@sha256:{GHCR_STATUS_API_DIGEST}"
)
# Minimal +netcat-openbsd derivative of GHCR_STATUS_API_DIGEST (Fast guest init).
# Dockerfile: benchmark/workloads/sweperf/Dockerfile.status-api-fast-nc
GHCR_STATUS_API_FAST_NC_DIGEST = (
    "12fbe34d12085eeb7ea91a45a177f2aeb9b158167214c4dcb423af5e5c051f52"
)
GHCR_STATUS_API_FAST_NC_IMAGE = (
    f"ghcr.io/natynaro/sweperf-django-11099@sha256:{GHCR_STATUS_API_FAST_NC_DIGEST}"
)
GHCR_STATUS_API_TRACE_SHA256 = (
    "67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a"
)
GHCR_STATUS_API_PROVENANCE = "ghcr_public_rebuilt_status_api_v1"
GHCR_STATUS_API_FAST_NC_PROVENANCE = "ghcr_public_rebuilt_status_api_fast_nc_v1"

# Historical images that must never be mixed into the new campaign.
HISTORICAL_IMAGE_DIGEST_MARKERS = (
    "261fcc3c65aa5a6c62669adce836a58352a0a45919567041294b8a6d1acb0985",
    "bafee0a0e0373932956891150eb7fee4ec5cf576a27fb6a55553e7e464f96ed0",
)


def _as_str_list(value: Sequence[Any]) -> List[str]:
    return [str(part) for part in value]


def resolve_container_command(config: Mapping[str, Any]) -> List[str]:
    """Return the container argv that must be launched.

    Precedence:
    1. Explicit ``container_command`` in acquire config.
    2. Explicit ``use_status_api_shim`` boolean.
    3. Known GHCR status-API digest / provenance label.
    4. Historical default ``python3 /replay.py /trace.json``.
    """
    explicit = config.get("container_command")
    if explicit is not None:
        if not isinstance(explicit, Sequence) or isinstance(explicit, (str, bytes)):
            raise TypeError("container_command must be a sequence of argv strings")
        return _as_str_list(explicit)

    use_shim = config.get("use_status_api_shim")
    if use_shim is True:
        return list(STATUS_API_SHIM_COMMAND)
    if use_shim is False:
        return list(HISTORICAL_REPLAY_COMMAND)

    image = str(config.get("image") or "")
    digest_label = str(
        config.get("digest_label") or config.get("provenance_label") or ""
    ).casefold()
    if (
        GHCR_STATUS_API_DIGEST in image
        or GHCR_STATUS_API_FAST_NC_DIGEST in image
        or "status_api" in digest_label
    ):
        return list(STATUS_API_SHIM_COMMAND)
    return list(HISTORICAL_REPLAY_COMMAND)


def resolve_cpu_memory(
    config: Mapping[str, Any],
    *,
    default_cpu: str = "2",
    default_memory: str = "4Gi",
) -> Tuple[str, str]:
    """Resolve CPU/memory from top-level keys or nested ``resources`` mapping."""
    resources = config.get("resources") or {}
    if not isinstance(resources, Mapping):
        raise TypeError("resources must be a mapping when provided")
    cpu = str(config.get("cpu") or resources.get("cpu") or default_cpu)
    memory = str(config.get("memory") or resources.get("memory") or default_memory)
    return cpu, memory


def is_historical_campaign_image(image: str) -> bool:
    return any(marker in image for marker in HISTORICAL_IMAGE_DIGEST_MARKERS)


def kubectl_not_found(proc: Any) -> bool:
    """True only when kubectl reports NotFound — never treat other errors as gone."""
    if getattr(proc, "returncode", 1) == 0:
        return False
    text = f"{getattr(proc, 'stderr', '') or ''}{getattr(proc, 'stdout', '') or ''}"
    lowered = text.casefold()
    return "notfound" in lowered.replace(" ", "") or "not found" in lowered


def merge_launch_meta(
    meta: MutableMapping[str, Any],
    *,
    image: str,
    command: Optional[Sequence[str]],
    cpu: str,
    memory: str,
    extra: Optional[Mapping[str, Any]] = None,
) -> None:
    """Record actual runtime launch settings on the logical handle meta."""
    meta["image"] = image
    meta["effective_container_command"] = list(command) if command is not None else None
    meta["uses_image_entrypoint"] = command is None
    meta["resource_limits"] = {"cpu": cpu, "memory": memory}
    if extra:
        meta.update(dict(extra))
