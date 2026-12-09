#!/usr/bin/env python3
"""Trace-derived cumulative verifier for django-11099.

Checks are justified by trace.regenerated-from-traj.json. Live reference
freezing (measured good/bad controls) remains a T4 gate.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional  # Any used by in_sandbox payload


CHECKPOINT_ACTIVE = {
    1: {
        "A_edit_file_present",
        "A_reproduce_absent_after_c1",
        "A_validators_path",
        "A_validators_unpatched_after_c1",
        "R_replay_progress_contiguous",
        "C_positive_validators_readable",
        "C_negative_nonexistent_helper_absent",
    },
    2: {
        "A_edit_file_present",
        "A_reproduce_present",
        "A_validators_path",
        "A_validators_patched_from_c2",
        "A_validators_old_pattern_gone_from_c2",
        "A_gap_functional_validator_behavior",
        "R_replay_progress_contiguous",
        "C_positive_validators_readable",
        "C_negative_nonexistent_helper_absent",
    },
    3: {
        "A_edit_file_present",
        "A_reproduce_present",
        "A_validators_path",
        "A_validators_patched_from_c2",
        "A_validators_old_pattern_gone_from_c2",
        "A_gap_functional_validator_behavior",
        "R_replay_progress_contiguous",
        "C_positive_validators_readable",
        "C_negative_nonexistent_helper_absent",
    },
    4: {
        "A_edit_file_absent",
        "A_reproduce_absent_after_c4",
        "A_validators_path",
        "A_validators_patched_from_c2",
        "A_validators_old_pattern_gone_from_c2",
        "A_gap_functional_validator_behavior",
        "R_replay_progress_contiguous",
        "C_positive_validators_readable",
        "C_negative_nonexistent_helper_absent",
    },
}

# Opt-in: evaluated when caller supplies in_sandbox_django (live driver does).
IN_SANDBOX_ASSERTION = "A_in_sandbox_django_validator"

VALIDATORS_REL = "django/contrib/auth/validators.py"
OLD_REGEX = r"regex = r'^[\w.@+-]+$'"
NEW_REGEX = r"regex = r'\A[\w.@+-]+\Z'"
NEW_PATTERN = r"\A[\w.@+-]+\Z"

CYCLE_END_STEP = {1: 4, 2: 8, 3: 12, 4: 15}

IN_SANDBOX_DJANGO_VALIDATOR = r"""
import importlib.util, json, sys
path = "/testbed/django/contrib/auth/validators.py"
spec = importlib.util.spec_from_file_location("scenario_a_validators", path)
if spec is None or spec.loader is None:
    print(json.dumps({"ok": False, "failure_class": "verification_infra_error", "detail": "spec_load_failed"}))
    sys.exit(0)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
validator = mod.ASCIIUsernameValidator()
# Read only the exception type; str(ValidationError) may require Django settings.
def _exc_name(exc):
    return type(exc).__name__
pos_ok = True
pos_err = ""
try:
    validator("alice")
except Exception as exc:
    pos_ok = False
    pos_err = _exc_name(exc)
neg_rejected = False
neg_err = "no_exception"
try:
    validator("alice\n")
except Exception as exc:
    neg_rejected = True
    neg_err = _exc_name(exc)
ok = bool(pos_ok and neg_rejected)
print(json.dumps({
    "ok": ok,
    "detail": "pos_ok=%s neg_rejected=%s pos_err=%s neg_err=%s" % (pos_ok, neg_rejected, pos_err, neg_err),
    "failure_class": "" if ok else "application_state_loss",
}))
"""


@dataclass
class CheckResult:
    assertion_id: str
    ok: bool
    detail: str
    failure_class: str = ""


Filesystem = Mapping[str, str]  # relative path -> file text (missing => absent)


def path_exists(fs: Filesystem, path: str) -> bool:
    return path in fs


def file_contains(fs: Filesystem, path: str, needle: str) -> Optional[bool]:
    if path not in fs:
        return None
    return needle in fs[path]


def _classify_missing(
    path: str,
    path_status: Optional[Mapping[str, str]],
    default: str = "application_state_loss",
) -> str:
    """Distinguish transport failures from true missing files when adapters report status."""
    if not path_status:
        return default
    st = path_status.get(path, "")
    if st == "transport_failure":
        return "transport_failure"
    if st == "missing":
        return "application_state_loss"
    return default


def evaluate_checkpoint(
    cycle: int,
    fs: Filesystem,
    last_completed_step: Optional[int] = None,
    path_status: Optional[Mapping[str, str]] = None,
    in_sandbox_django: Optional[Mapping[str, Any]] = None,
) -> List[CheckResult]:
    if cycle not in CHECKPOINT_ACTIVE:
        raise ValueError(f"unknown checkpoint cycle {cycle}")

    results: List[CheckResult] = []
    active = CHECKPOINT_ACTIVE[cycle]

    def add(assertion_id: str, ok: bool, detail: str, failure_class: str) -> None:
        results.append(
            CheckResult(
                assertion_id=assertion_id,
                ok=ok,
                detail=detail,
                failure_class="" if ok else failure_class,
            )
        )

    if "A_edit_file_present" in active:
        ok = path_exists(fs, "edit_file.py")
        add(
            "A_edit_file_present",
            ok,
            "edit_file.py exists" if ok else "missing edit_file.py",
            _classify_missing("edit_file.py", path_status),
        )
    if "A_edit_file_absent" in active:
        # Transport failure while checking absence must not look like success.
        if path_status and path_status.get("edit_file.py") == "transport_failure":
            add(
                "A_edit_file_absent",
                False,
                "transport_failure while checking edit_file.py absence",
                "transport_failure",
            )
        else:
            ok = not path_exists(fs, "edit_file.py")
            add(
                "A_edit_file_absent",
                ok,
                "edit_file.py absent" if ok else "edit_file.py still present",
                "application_state_loss",
            )
    if "A_reproduce_absent_after_c1" in active or "A_reproduce_absent_after_c4" in active:
        aid = "A_reproduce_absent_after_c1" if cycle == 1 else "A_reproduce_absent_after_c4"
        if path_status and path_status.get("reproduce_issue.py") == "transport_failure":
            add(aid, False, "transport_failure while checking reproduce_issue.py", "transport_failure")
        else:
            ok = not path_exists(fs, "reproduce_issue.py")
            add(aid, ok, "reproduce_issue.py absent" if ok else "reproduce_issue.py present", "application_state_loss")
    if "A_reproduce_present" in active:
        ok = path_exists(fs, "reproduce_issue.py")
        add(
            "A_reproduce_present",
            ok,
            "reproduce_issue.py exists" if ok else "missing reproduce_issue.py",
            _classify_missing("reproduce_issue.py", path_status),
        )
    if "A_validators_path" in active:
        ok = path_exists(fs, "django/contrib/auth/validators.py")
        add(
            "A_validators_path",
            ok,
            "validators.py exists" if ok else "missing validators.py",
            _classify_missing("django/contrib/auth/validators.py", path_status),
        )
    if "A_validators_unpatched_after_c1" in active:
        contains = file_contains(fs, "django/contrib/auth/validators.py", r"regex = r'^[\w.@+-]+$'")
        ok = contains is True
        add(
            "A_validators_unpatched_after_c1",
            ok,
            "old regex present" if ok else f"old regex check failed (contains={contains})",
            "application_state_loss",
        )
    if "A_validators_patched_from_c2" in active:
        contains = file_contains(fs, "django/contrib/auth/validators.py", r"regex = r'\A[\w.@+-]+\Z'")
        ok = contains is True
        add(
            "A_validators_patched_from_c2",
            ok,
            "new regex present" if ok else f"new regex missing (contains={contains})",
            "application_state_loss",
        )
    if "A_validators_old_pattern_gone_from_c2" in active:
        contains = file_contains(fs, "django/contrib/auth/validators.py", r"regex = r'^[\w.@+-]+$'")
        ok = contains is False
        add(
            "A_validators_old_pattern_gone_from_c2",
            ok,
            "old regex absent" if ok else f"old regex still present (contains={contains})",
            "application_state_loss",
        )
    if "R_replay_progress_contiguous" in active:
        expected = CYCLE_END_STEP[cycle]
        ok = last_completed_step == expected
        add(
            "R_replay_progress_contiguous",
            ok,
            f"last_completed_step={last_completed_step} expected={expected}",
            "replay_server_state_loss",
        )
    if "C_positive_validators_readable" in active:
        ok = path_exists(fs, VALIDATORS_REL) and bool(fs.get(VALIDATORS_REL, "").strip())
        add(
            "C_positive_validators_readable",
            ok,
            "validators.py readable non-empty" if ok else "validators.py missing/empty",
            "verification_infra_error" if not path_exists(fs, VALIDATORS_REL) else "application_state_loss",
        )
    if "C_negative_nonexistent_helper_absent" in active:
        ok = not path_exists(fs, "definitely_not_created_by_trace.py")
        add(
            "C_negative_nonexistent_helper_absent",
            ok,
            "negative-control path absent" if ok else "unexpected negative-control path present",
            "verification_infra_error",
        )
    if "A_gap_functional_validator_behavior" in active:
        text = fs.get(VALIDATORS_REL, "")
        # Independent of Django imports: the patched regex must reject a trailing newline.
        ok = False
        detail = "validators unavailable"
        if NEW_PATTERN in text or NEW_REGEX in text:
            try:
                compiled = re.compile(NEW_PATTERN)
                pos = bool(compiled.fullmatch("alice"))
                neg = compiled.fullmatch("alice\n") is None
                ok = pos and neg
                detail = f"positive_alice={pos} negative_alice_newline_rejected={neg}"
            except re.error as exc:
                detail = f"regex compile failed: {exc}"
        else:
            detail = "patched \\A...\\Z pattern not found for functional check"
        add(
            "A_gap_functional_validator_behavior",
            ok,
            detail,
            "application_state_loss",
        )
    if in_sandbox_django is not None and cycle >= 2:
        ok = bool(in_sandbox_django.get("ok"))
        detail = str(
            in_sandbox_django.get("detail")
            or in_sandbox_django.get("error")
            or in_sandbox_django
        )
        fc = str(in_sandbox_django.get("failure_class") or "application_state_loss")
        add(IN_SANDBOX_ASSERTION, ok, detail, fc)

    return results


def all_passed(results: List[CheckResult]) -> bool:
    return all(r.ok for r in results)


def results_to_jsonable(results: List[CheckResult]) -> List[Dict[str, Any]]:
    return [
        {
            "assertion_id": r.assertion_id,
            "ok": r.ok,
            "detail": r.detail,
            "failure_class": r.failure_class,
        }
        for r in results
    ]
