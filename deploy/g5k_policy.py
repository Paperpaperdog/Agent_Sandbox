#!/usr/bin/env python3
"""Grid'5000 default-queue Usage Policy guardrails (Europe/Paris time).

Enforces the official Grid'5000 default-queue rules before submitting OAR or
EnOSlib reservations:
  - No crossing weekday 09:00 or 19:00 Europe/Paris boundaries, except:
      * Crossing 19:00 is allowed for jobs submitted at or after 17:00 the same day.
      * Crossing 09:00 is allowed for jobs submitted earlier the same calendar day
        (portion after 09:00 still counts toward daily quota).
  - Outside weekends (Fri 19:00 -> Mon 09:00), jobs must not exceed 14:00:00.
  - Supports OAR `-t day` (weekday 09:00-19:00) and `-t night` (19:00-09:00 /
    weekends), plus `auto` selection for immediate bare-metal reservations.

Reference: https://www.grid5000.fr/w/Grid5000:UsagePolicy
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Iterable, List, Sequence
from zoneinfo import ZoneInfo

PARIS_TZ = ZoneInfo("Europe/Paris")
MAX_WEEKDAY_DAYTIME_SECONDS = 10 * 3600  # 09:00 -> 19:00
MAX_NON_WEEKEND_SECONDS = 14 * 3600  # 19:00 -> 09:00
DAY_CLAMP_MARGIN_SECONDS = 5 * 60
MIN_CLAMPED_SECONDS = 15 * 60


def parse_walltime_seconds(value: str | int) -> int:
    """Parse HH:MM:SS, HH:MM, or integer seconds into positive seconds."""
    if isinstance(value, int):
        if value <= 0:
            raise ValueError(f"walltime must be > 0 seconds, got {value}")
        return value
    raw = str(value or "").strip()
    if not raw:
        raise ValueError("walltime is empty")
    if raw.isdigit():
        sec = int(raw)
        if sec <= 0:
            raise ValueError(f"walltime must be > 0 seconds, got {raw}")
        return sec
    parts = raw.split(":")
    if len(parts) not in (2, 3) or not all(p.isdigit() for p in parts):
        raise ValueError(f"invalid walltime format {raw!r}; expected HH:MM:SS")
    hours = int(parts[0])
    minutes = int(parts[1])
    seconds = int(parts[2]) if len(parts) == 3 else 0
    if minutes >= 60 or seconds >= 60:
        raise ValueError(f"invalid walltime components in {raw!r}")
    total = hours * 3600 + minutes * 60 + seconds
    if total <= 0:
        raise ValueError(f"walltime must be > 0 seconds, got {raw!r}")
    return total


def format_walltime(seconds: int) -> str:
    """Format seconds as HH:MM:SS."""
    sec = max(0, int(seconds))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def _to_paris(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(PARIS_TZ)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=PARIS_TZ)
    return dt.astimezone(PARIS_TZ)


def _paris_at(d: date, hour: int, minute: int = 0) -> datetime:
    return datetime(d.year, d.month, d.day, hour, minute, 0, tzinfo=PARIS_TZ)


def _is_weekday(d: date) -> bool:
    return d.weekday() < 5


def _is_in_weekend_window(start: datetime, end: datetime) -> bool:
    """True iff [start, end] lies wholly inside Fri 19:00 -> Mon 09:00."""
    cur = start.date()
    while cur <= end.date():
        if _is_weekday(cur):
            day_start = _paris_at(cur, 9, 0)
            day_end = _paris_at(cur, 19, 0)
            # Any overlap with weekday [09:00, 19:00) is outside the weekend window.
            if start < day_end and end > day_start:
                return False
            # Also exclude Mon-Thu overnight blocks (e.g. Mon 20:00 -> Tue 08:00).
            if cur.weekday() in (0, 1, 2, 3) and end > day_end:
                return False
            if cur.weekday() in (1, 2, 3, 4) and start < day_start:
                return False
        cur += timedelta(days=1)
    return True


def _next_weekday_morning_boundary(after: datetime) -> datetime:
    """Return the next Mon-Fri 09:00 strictly after `after`."""
    cur = after.date()
    while True:
        if _is_weekday(cur):
            b09 = _paris_at(cur, 9, 0)
            if b09 > after:
                return b09
        cur += timedelta(days=1)


def _normalize_job_types(job_types: Iterable[str] | None) -> List[str]:
    out: List[str] = []
    for item in job_types or ():
        tok = str(item or "").strip()
        if tok and tok not in out:
            out.append(tok)
    return out


@dataclass
class PolicyDecision:
    ok: bool
    walltime: str
    walltime_seconds: int
    job_types: List[str]
    start_paris: str
    end_paris: str
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    clamped: bool = False
    max_legal_walltime: str | None = None

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "walltime": self.walltime,
            "walltime_seconds": self.walltime_seconds,
            "job_types": list(self.job_types),
            "start_paris": self.start_paris,
            "end_paris": self.end_paris,
            "reasons": list(self.reasons),
            "warnings": list(self.warnings),
            "clamped": self.clamped,
            "max_legal_walltime": self.max_legal_walltime,
        }


def validate_reservation(
    *,
    walltime: str | int,
    job_types: Sequence[str] | None = None,
    time_window: str = "auto",
    now: datetime | None = None,
    start_time: datetime | None = None,
    auto_clamp_day: bool = False,
    allow_queued_window: bool = False,
) -> PolicyDecision:
    """Validate a Grid'5000 default-queue reservation against the Usage Policy.

    Args:
        walltime: Requested duration (`HH:MM:SS` or seconds).
        job_types: Existing OAR job types (e.g. `["deploy"]`, `["day"]`, `["night"]`).
        time_window: `"auto"` | `"day"` | `"night"` | `"none"`.
            - `"auto"`: adds `"day"` during weekday 09:00-16:59 Paris time;
              leaves unconstrained (allowing the >=17:00 crossing exception and
              weekends) outside weekday 09:00-16:59 while still checking all
              09:00/19:00/14h boundaries.
            - `"day"`: enforces OAR `-t day` (weekday 09:00-19:00).
            - `"night"`: enforces OAR `-t night` (19:00-09:00 / weekends).
            - `"none"`: keeps `job_types` as provided and validates boundaries.
        now: Submission timestamp (defaults to current Europe/Paris time).
        start_time: Expected job start timestamp (defaults to `now`).
        auto_clamp_day: When True and a daytime job would cross 19:00, clamp its
            walltime to `18:55` Paris time if >= 15 minutes remain.
        allow_queued_window: When True, allow submitting `-t day` outside daytime
            or `-t night` during daytime (intentional queued submission).
    """
    submit_dt = _to_paris(now)
    start_dt = _to_paris(start_time) if start_time is not None else submit_dt
    sec = parse_walltime_seconds(walltime)
    types = _normalize_job_types(job_types)
    window = str(time_window or "auto").strip().lower()

    if window not in ("auto", "day", "night", "none"):
        raise ValueError(
            f"invalid time_window {time_window!r}; expected auto|day|night|none"
        )

    if window == "day" and "day" not in types:
        types.append("day")
    elif window == "night" and "night" not in types:
        types.append("night")
    elif window == "auto" and "day" not in types and "night" not in types:
        if _is_weekday(start_dt.date()) and 9 <= start_dt.hour < 17:
            types.append("day")

    reasons: List[str] = []
    warnings: List[str] = []
    clamped = False
    max_legal_sec: int | None = None

    if "day" in types and "night" in types:
        reasons.append("conflicting_job_types_day_and_night")

    # 1) Explicit `-t day` window checks (weekday 09:00-19:00).
    if "day" in types:
        if sec > MAX_WEEKDAY_DAYTIME_SECONDS:
            reasons.append(
                f"day_job_exceeds_10h_window ({format_walltime(sec)} > 10:00:00)"
            )
            max_legal_sec = MAX_WEEKDAY_DAYTIME_SECONDS

        in_daytime = _is_weekday(start_dt.date()) and (9 <= start_dt.hour < 19)
        if not in_daytime:
            if not allow_queued_window:
                reasons.append(
                    "outside_weekday_daytime_09_19: current Paris time is "
                    f"{start_dt.strftime('%a %H:%M')}; use night/weekend config "
                    "(deploy/cluster-enoslib or G5K_TIME_WINDOW=night) or set "
                    "G5K_ALLOW_QUEUED_WINDOW=1 to queue for next weekday 09:00"
                )
            else:
                warnings.append(
                    "job_type=day submitted outside 09:00-19:00 will queue until next weekday 09:00"
                )
        else:
            b19 = _paris_at(start_dt.date(), 19, 0)
            rem = int((b19 - start_dt).total_seconds())
            if start_dt + timedelta(seconds=sec) > b19:
                if auto_clamp_day and rem - DAY_CLAMP_MARGIN_SECONDS >= MIN_CLAMPED_SECONDS:
                    sec = rem - DAY_CLAMP_MARGIN_SECONDS
                    clamped = True
                    warnings.append(
                        f"clamped daytime walltime to {format_walltime(sec)} "
                        "(ends 18:55 Europe/Paris before 19:00 boundary)"
                    )
                else:
                    max_legal_sec = max(0, rem)
                    reasons.append(
                        f"crosses_weekday_19_00_boundary: ends at "
                        f"{(start_dt + timedelta(seconds=sec)).strftime('%H:%M')} Europe/Paris; "
                        f"max walltime before 19:00 is {format_walltime(max_legal_sec)} "
                        "(or wait until >=17:00 without -t day, or set G5K_AUTO_CLAMP_DAY=1)"
                    )

    # 2) Explicit `-t night` window checks (weekday 19:00-09:00 or Fri 19:00 -> Mon 09:00).
    if "night" in types:
        in_daytime = _is_weekday(start_dt.date()) and (9 <= start_dt.hour < 19)
        effective_start = start_dt
        if in_daytime:
            if not allow_queued_window:
                reasons.append(
                    "night_job_submitted_during_daytime: current Paris time is "
                    f"{start_dt.strftime('%a %H:%M')}; -t night jobs wait until 19:00. "
                    "Use deploy/cluster-enoslib-day (or G5K_TIME_WINDOW=day) for daytime, "
                    "or set G5K_ALLOW_QUEUED_WINDOW=1 to queue for 19:00"
                )
            else:
                effective_start = _paris_at(start_dt.date(), 19, 0)
                warnings.append(
                    f"job_type=night submitted during daytime will wait until {effective_start.strftime('%a %H:%M')} Europe/Paris"
                )

        # Check whether the effective night window stays before next weekday 09:00.
        next_b09 = _next_weekday_morning_boundary(effective_start)
        eff_end = effective_start + timedelta(seconds=sec)
        if not _is_in_weekend_window(effective_start, eff_end) and sec > MAX_NON_WEEKEND_SECONDS:
            reasons.append(
                f"exceeds_14h_weekday_limit ({format_walltime(sec)} > 14:00:00)"
            )
            max_legal_sec = min(max_legal_sec, MAX_NON_WEEKEND_SECONDS) if max_legal_sec is not None else MAX_NON_WEEKEND_SECONDS
        if eff_end > next_b09:
            rem_night = max(0, int((next_b09 - effective_start).total_seconds()))
            max_legal_sec = min(max_legal_sec, rem_night) if max_legal_sec is not None else rem_night
            reasons.append(
                f"crosses_weekday_09_00_boundary: ends at {eff_end.strftime('%a %H:%M')} "
                f"Europe/Paris past {next_b09.strftime('%a 09:00')}; "
                f"max walltime before 09:00 is {format_walltime(rem_night)}"
            )

    end_dt = start_dt + timedelta(seconds=sec)

    # 3) General default-queue boundary checks (when not exclusively queued via night/day).
    if "day" not in types and "night" not in types:
        if not _is_in_weekend_window(start_dt, end_dt) and sec > MAX_NON_WEEKEND_SECONDS:
            reasons.append(
                f"exceeds_14h_weekday_limit ({format_walltime(sec)} > 14:00:00 outside weekends)"
            )
            max_legal_sec = MAX_NON_WEEKEND_SECONDS

        cur = start_dt.date()
        while cur <= end_dt.date():
            if _is_weekday(cur):
                b09 = _paris_at(cur, 9, 0)
                b19 = _paris_at(cur, 19, 0)
                if start_dt < b19 < end_dt:
                    # Exception: crossing 19:00 allowed if submitted >= 17:00 same day.
                    if not (submit_dt.date() == cur and submit_dt.hour >= 17):
                        rem = max(0, int((b19 - start_dt).total_seconds()))
                        max_legal_sec = min(max_legal_sec, rem) if max_legal_sec is not None else rem
                        reasons.append(
                            f"crosses_weekday_19_00_boundary: submitted at "
                            f"{submit_dt.strftime('%a %H:%M')} (<17:00) and ends at "
                            f"{end_dt.strftime('%a %H:%M')} Europe/Paris; "
                            f"max walltime before 19:00 is {format_walltime(rem)}"
                        )
                    else:
                        warnings.append(
                            "using >=17:00 same-day exception to cross 19:00 boundary"
                        )
                if start_dt < b09 < end_dt:
                    # Exception: crossing 09:00 allowed only if submitted the same calendar day.
                    if submit_dt.date() != cur:
                        rem = max(0, int((b09 - start_dt).total_seconds()))
                        max_legal_sec = min(max_legal_sec, rem) if max_legal_sec is not None else rem
                        reasons.append(
                            f"crosses_weekday_09_00_boundary: submitted on "
                            f"{submit_dt.strftime('%a %Y-%m-%d %H:%M')} and crosses "
                            f"{b09.strftime('%a 09:00')} Europe/Paris; "
                            f"max walltime before 09:00 is {format_walltime(rem)}"
                        )
                    else:
                        warnings.append(
                            "crossing 09:00 on same-day submission (portion after 09:00 counts toward daily quota)"
                        )
            cur += timedelta(days=1)

    if sec <= 3600 and _is_weekday(start_dt.date()) and 9 <= start_dt.hour < 19 and not reasons:
        warnings.append(
            "immediate <=01:00:00 daytime job is excluded from Grid'5000 daily core-hour quota"
        )

    return PolicyDecision(
        ok=not reasons,
        walltime=format_walltime(sec),
        walltime_seconds=sec,
        job_types=types,
        start_paris=start_dt.isoformat(timespec="seconds"),
        end_paris=end_dt.isoformat(timespec="seconds"),
        reasons=reasons,
        warnings=warnings,
        clamped=clamped,
        max_legal_walltime=format_walltime(max_legal_sec) if max_legal_sec is not None else None,
    )


def enforce_or_exit(
    *,
    walltime: str | int,
    job_types: Sequence[str] | None = None,
    time_window: str = "auto",
    auto_clamp_day: bool = False,
    allow_queued_window: bool = False,
) -> PolicyDecision:
    """Validate policy using env flags; abort with SystemExit(2) on violation."""
    if os.environ.get("G5K_SKIP_POLICY_CHECK", "").strip() == "1":
        sec = parse_walltime_seconds(walltime)
        now = _to_paris(None)
        return PolicyDecision(
            ok=True,
            walltime=format_walltime(sec),
            walltime_seconds=sec,
            job_types=_normalize_job_types(job_types),
            start_paris=now.isoformat(timespec="seconds"),
            end_paris=(now + timedelta(seconds=sec)).isoformat(timespec="seconds"),
            warnings=["G5K_SKIP_POLICY_CHECK=1 bypassed local policy validation"],
        )

    clamp = auto_clamp_day or os.environ.get("G5K_AUTO_CLAMP_DAY", "").strip() == "1"
    allow_q = (
        allow_queued_window
        or os.environ.get("G5K_ALLOW_QUEUED_WINDOW", "").strip() == "1"
    )
    decision = validate_reservation(
        walltime=walltime,
        job_types=job_types,
        time_window=time_window,
        auto_clamp_day=clamp,
        allow_queued_window=allow_q,
    )
    if not decision.ok:
        sys.stderr.write("ERROR: Grid'5000 Usage Policy check failed:\n")
        for r in decision.reasons:
            sys.stderr.write(f"  - {r}\n")
        sys.stderr.write(
            "  Tip: run `usagepolicycheck -t` on the Grid'5000 frontend to check your quota.\n"
        )
        raise SystemExit(2)
    return decision


def _main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate Grid'5000 default-queue reservation against Usage Policy."
    )
    parser.add_argument("--walltime", required=True, help="HH:MM:SS or seconds")
    parser.add_argument(
        "--job-type",
        action="append",
        default=[],
        help="OAR job type (repeatable, e.g. --job-type deploy --job-type day)",
    )
    parser.add_argument(
        "--window",
        default="auto",
        choices=("auto", "day", "night", "none"),
        help="Time-window policy mode (default: auto)",
    )
    parser.add_argument(
        "--auto-clamp-day",
        action="store_true",
        help="Trim daytime walltime to 18:55 Europe/Paris if it would cross 19:00",
    )
    parser.add_argument(
        "--allow-queued-window",
        action="store_true",
        help="Allow submitting -t day outside daytime or -t night during daytime",
    )
    parser.add_argument(
        "--now",
        default="",
        help="Optional ISO-8601 override timestamp (for testing)",
    )
    parser.add_argument(
        "--shell",
        action="store_true",
        help="Print shell assignments (POLICY_WALLTIME, POLICY_WALLTIME_SECONDS, POLICY_OAR_TYPES)",
    )
    args = parser.parse_args(argv)

    now_dt = datetime.fromisoformat(args.now) if args.now else None
    if now_dt is not None:
        decision = validate_reservation(
            walltime=args.walltime,
            job_types=args.job_type,
            time_window=args.window,
            now=now_dt,
            auto_clamp_day=args.auto_clamp_day
            or os.environ.get("G5K_AUTO_CLAMP_DAY", "").strip() == "1",
            allow_queued_window=args.allow_queued_window
            or os.environ.get("G5K_ALLOW_QUEUED_WINDOW", "").strip() == "1",
        )
        if not decision.ok:
            sys.stderr.write("ERROR: Grid'5000 Usage Policy check failed:\n")
            for r in decision.reasons:
                sys.stderr.write(f"  - {r}\n")
            return 2
    else:
        decision = enforce_or_exit(
            walltime=args.walltime,
            job_types=args.job_type,
            time_window=args.window,
            auto_clamp_day=args.auto_clamp_day,
            allow_queued_window=args.allow_queued_window,
        )

    if args.shell:
        oar_flags = " ".join(f"-t {t}" for t in decision.job_types)
        print(f"POLICY_WALLTIME={decision.walltime}")
        print(f"POLICY_WALLTIME_SECONDS={decision.walltime_seconds}")
        print(f"POLICY_OAR_TYPES='{oar_flags}'")
        print(f"POLICY_START_PARIS='{decision.start_paris}'")
        print(f"POLICY_END_PARIS='{decision.end_paris}'")
    else:
        print(json.dumps(decision.to_dict(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
