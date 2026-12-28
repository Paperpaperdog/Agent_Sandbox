"""Compatibility and v2 instrumentation shim for the SWE-perf replay server.

Wraps upstream `/replay.py` to:
1. Expose per-job `exit_code`, `completed_step`, and monotonic `server_exec_ms`
   on `/status?job_id=...`.
2. Register clean `SIGTERM` / `SIGINT` handlers so PID 1 exits promptly on Pod
   deletion instead of waiting 30 s for Kubernetes `terminationGracePeriodSeconds`.
3. Expose a non-mutating `/probe` endpoint (POST JSON `{"nonce": ...}` or
   GET `/probe?nonce=...`) that actually executes a fresh subprocess command
   without advancing `last_completed_step` or touching `/testbed`.

Note: deploying these v2 shim capabilities on live clusters requires building a
new v2-tagged image digest—never overwrite historical frozen image `12fbe34d…`.
"""

from __future__ import annotations

import http.server
import json
import os
import re
import runpy
import shutil
import signal
import subprocess
import sys
import time
import urllib.parse
from typing import Any, Callable, Dict, Mapping, Optional


_NONCE_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_TERMINAL_STATES = frozenset({"COMPLETED", "FAILED"})
_START_HOOK_NAMES = ("create_job", "start_job", "submit_job", "register_job")
_FINISH_HOOK_NAMES = (
    "complete_job",
    "finish_job",
    "fail_job",
    "update_job",
    "set_job_status",
)
_SERVER_CLOCK_DOMAIN = "server_monotonic"


def install_signal_handlers(
    *,
    on_shutdown: Optional[Callable[[int], None]] = None,
    exit_fn: Callable[[int], Any] = sys.exit,
) -> Dict[int, Any]:
    """Install graceful SIGTERM/SIGINT handlers so PID 1 exits cleanly on delete."""
    installed: Dict[int, Any] = {}

    def _handle(signum: int, _frame: Any) -> None:
        if on_shutdown is not None:
            on_shutdown(signum)
        exit_fn(0)

    for sig_name in ("SIGTERM", "SIGINT"):
        sig = getattr(signal, sig_name, None)
        if sig is None:
            continue
        try:
            signal.signal(sig, _handle)
            installed[int(sig)] = _handle
        except (OSError, ValueError):
            # Ignore when called outside main thread or unsupported platform signal.
            continue
    return installed


def validate_probe_nonce(nonce: Any) -> str:
    if not isinstance(nonce, str) or not _NONCE_RE.match(nonce):
        raise ValueError(
            "probe nonce must be a non-empty ASCII token matching ^[A-Za-z0-9._:-]{1,128}$"
        )
    return nonce


def run_non_mutating_probe(
    nonce: str,
    *,
    timeout_s: float = 10.0,
    clock_ns: Callable[[], int] = time.monotonic_ns,
) -> Dict[str, Any]:
    """Execute a real, non-mutating command echoing ``nonce`` without touching /testbed."""
    clean_nonce = validate_probe_nonce(nonce)
    sh_bin = "/bin/sh" if os.path.exists("/bin/sh") else shutil.which("sh")
    if sh_bin:
        argv = [sh_bin, "-c", 'printf "%s" "$1"', "probe", clean_nonce]
    else:
        argv = [
            sys.executable,
            "-c",
            "import sys; sys.stdout.write(sys.argv[1])",
            clean_nonce,
        ]

    # Run from a neutral directory so /testbed is never read or mutated.
    neutral_cwd = "/tmp" if os.path.isdir("/tmp") else None
    t0 = clock_ns()
    proc = subprocess.run(
        argv,
        cwd=neutral_cwd,
        capture_output=True,
        text=True,
        timeout=timeout_s,
        check=False,
    )
    t1 = clock_ns()
    exec_ms = max(0.0, (t1 - t0) / 1_000_000.0)
    ok = proc.returncode == 0 and proc.stdout == clean_nonce
    return {
        "ok": ok,
        "exit_code": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "nonce": clean_nonce,
        "mutated_trace_progress": False,
        "probe_exec_ms": exec_ms,
        "server_clock_domain": _SERVER_CLOCK_DOMAIN,
    }


def record_job_timing(
    state: Any,
    job_id: str,
    start_mono_ns: int,
    end_mono_ns: int,
) -> float:
    """Attach server-side monotonic timing directly onto a job record."""
    if end_mono_ns < start_mono_ns:
        raise ValueError(
            f"reversed server monotonic timestamps: {end_mono_ns} < {start_mono_ns}"
        )
    exec_ms = (end_mono_ns - start_mono_ns) / 1_000_000.0
    lock = getattr(state, "lock")
    jobs = getattr(state, "jobs")
    with lock:
        job = jobs.get(job_id)
        if job is not None:
            job["server_start_mono_ns"] = int(start_mono_ns)
            job["server_end_mono_ns"] = int(end_mono_ns)
            job["server_exec_ms"] = exec_ms
    return exec_ms


def _extract_job_id(args: tuple[Any, ...], kwargs: Mapping[str, Any], ret: Any) -> Optional[str]:
    if isinstance(ret, str) and ret:
        return ret
    if isinstance(ret, Mapping) and isinstance(ret.get("job_id"), str):
        return ret["job_id"]
    if isinstance(kwargs.get("job_id"), str):
        return kwargs["job_id"]
    if args and isinstance(args[0], str):
        return args[0]
    return None


def _compute_job_server_exec_ms(job: Mapping[str, Any]) -> Optional[float]:
    explicit = job.get("server_exec_ms")
    if isinstance(explicit, (int, float)) and not isinstance(explicit, bool) and explicit >= 0:
        return float(explicit)
    start_ns = job.get("server_start_mono_ns")
    end_ns = job.get("server_end_mono_ns")
    if (
        isinstance(start_ns, int)
        and isinstance(end_ns, int)
        and not isinstance(start_ns, bool)
        and not isinstance(end_ns, bool)
        and end_ns >= start_ns
    ):
        return (end_ns - start_ns) / 1_000_000.0
    return None


def patch_execution_state(
    namespace: Mapping[str, Any],
    *,
    clock_ns: Callable[[], int] = time.monotonic_ns,
) -> None:
    """Expose exit_code, completed_step, and server_exec_ms on job status responses."""
    state_type = namespace.get("ExecutionState")
    if state_type is None:
        raise RuntimeError("replay.py does not define ExecutionState")
    if getattr(state_type, "_status_api_shim_patched", False):
        return

    original_get_status = state_type.get_job_status

    def _stamp_start(self: Any, job_id: Optional[str], ts_ns: int) -> None:
        if not job_id:
            return
        lock = getattr(self, "lock")
        jobs = getattr(self, "jobs")
        with lock:
            job = jobs.get(job_id)
            if isinstance(job, dict) and "server_start_mono_ns" not in job:
                job["server_start_mono_ns"] = int(ts_ns)

    def _stamp_finish_if_terminal(self: Any, job_id: Optional[str], ts_ns: int) -> None:
        if not job_id:
            return
        lock = getattr(self, "lock")
        jobs = getattr(self, "jobs")
        with lock:
            job = jobs.get(job_id)
            if not isinstance(job, dict):
                return
            if job.get("status") not in _TERMINAL_STATES:
                return
            if "server_end_mono_ns" not in job:
                job["server_end_mono_ns"] = int(ts_ns)
            start_ns = job.get("server_start_mono_ns")
            if isinstance(start_ns, int) and job["server_end_mono_ns"] >= start_ns:
                job["server_exec_ms"] = (job["server_end_mono_ns"] - start_ns) / 1_000_000.0

    for hook_name in _START_HOOK_NAMES:
        orig_hook = getattr(state_type, hook_name, None)
        if not callable(orig_hook):
            continue

        def _make_start_wrapper(fn: Callable[..., Any]) -> Callable[..., Any]:
            def _wrapped(self: Any, *args: Any, **kwargs: Any) -> Any:
                t0 = clock_ns()
                ret = fn(self, *args, **kwargs)
                job_id = _extract_job_id(args, kwargs, ret)
                _stamp_start(self, job_id, t0)
                return ret

            return _wrapped

        setattr(state_type, hook_name, _make_start_wrapper(orig_hook))

    for hook_name in _FINISH_HOOK_NAMES:
        orig_hook = getattr(state_type, hook_name, None)
        if not callable(orig_hook):
            continue

        def _make_finish_wrapper(fn: Callable[..., Any]) -> Callable[..., Any]:
            def _wrapped(self: Any, *args: Any, **kwargs: Any) -> Any:
                ret = fn(self, *args, **kwargs)
                t1 = clock_ns()
                job_id = _extract_job_id(args, kwargs, ret)
                _stamp_finish_if_terminal(self, job_id, t1)
                return ret

            return _wrapped

        setattr(state_type, hook_name, _make_finish_wrapper(orig_hook))

    def get_job_status(self: Any, job_id: str) -> Any:
        result = original_get_status(self, job_id)
        if result is None:
            return result
        lock = getattr(self, "lock")
        jobs = getattr(self, "jobs")
        with lock:
            job = jobs.get(job_id)
            if job is not None:
                for field in ("exit_code", "completed_step"):
                    value = job.get(field)
                    if value is not None:
                        result[field] = value
                server_exec_ms = _compute_job_server_exec_ms(job)
                if server_exec_ms is not None:
                    result["server_exec_ms"] = server_exec_ms
                    result["server_clock_domain"] = _SERVER_CLOCK_DOMAIN
        return result

    state_type.get_job_status = get_job_status
    state_type._status_api_shim_patched = True


def _write_json_response(
    handler: http.server.BaseHTTPRequestHandler,
    status_code: int,
    payload: Mapping[str, Any],
) -> None:
    body = json.dumps(payload, sort_keys=True).encode("utf-8")
    handler.send_response(status_code)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def patch_http_handler(
    namespace: Mapping[str, Any],
    *,
    probe_runner: Callable[[str], Dict[str, Any]] = run_non_mutating_probe,
) -> bool:
    """Add non-mutating GET/POST /probe to any BaseHTTPRequestHandler in replay.py."""
    patched_any = False
    for obj in namespace.values():
        if (
            isinstance(obj, type)
            and issubclass(obj, http.server.BaseHTTPRequestHandler)
            and obj is not http.server.BaseHTTPRequestHandler
            and not getattr(obj, "_probe_shim_patched", False)
        ):
            orig_get = getattr(obj, "do_GET", None)
            orig_post = getattr(obj, "do_POST", None)

            def _make_do_get(fn: Optional[Callable[..., Any]]) -> Callable[..., Any]:
                def do_GET(self: http.server.BaseHTTPRequestHandler) -> Any:
                    parsed = urllib.parse.urlparse(self.path)
                    if parsed.path == "/probe":
                        params = urllib.parse.parse_qs(parsed.query)
                        nonce = (params.get("nonce") or [""])[0]
                        try:
                            res = probe_runner(nonce)
                        except ValueError as exc:
                            _write_json_response(self, 400, {"ok": False, "error": str(exc)})
                            return None
                        _write_json_response(self, 200 if res.get("ok") else 500, res)
                        return None
                    if callable(fn):
                        return fn(self)
                    self.send_error(404)
                    return None

                return do_GET

            def _make_do_post(fn: Optional[Callable[..., Any]]) -> Callable[..., Any]:
                def do_POST(self: http.server.BaseHTTPRequestHandler) -> Any:
                    parsed = urllib.parse.urlparse(self.path)
                    if parsed.path == "/probe":
                        length = int(self.headers.get("Content-Length") or "0")
                        raw = self.rfile.read(length) if length > 0 else b""
                        try:
                            body = json.loads(raw.decode("utf-8")) if raw else {}
                            nonce = body.get("nonce") if isinstance(body, dict) else None
                            res = probe_runner(nonce)  # type: ignore[arg-type]
                        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                            _write_json_response(self, 400, {"ok": False, "error": str(exc)})
                            return None
                        _write_json_response(self, 200 if res.get("ok") else 500, res)
                        return None
                    if callable(fn):
                        return fn(self)
                    self.send_error(404)
                    return None

                return do_POST

            obj.do_GET = _make_do_get(orig_get)
            obj.do_POST = _make_do_post(orig_post)
            obj._probe_shim_patched = True
            patched_any = True
    return patched_any


def main() -> None:
    install_signal_handlers()
    replay = runpy.run_path("/replay.py", run_name="sweperf_replay")
    patch_execution_state(replay)
    patch_http_handler(replay)
    replay["main"]()


if __name__ == "__main__":
    main()
