"""Offline unit tests for Grid'5000 Usage Policy guardrails in deploy/."""

from __future__ import annotations

import subprocess
import sys
import tomllib
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

DEPLOY_DIR = Path(__file__).resolve().parent
if str(DEPLOY_DIR) not in sys.path:
    sys.path.insert(0, str(DEPLOY_DIR))

from g5k_policy import PARIS_TZ, parse_walltime_seconds, validate_reservation  # noqa: E402


def _paris(y: int, m: int, d: int, hh: int, mm: int = 0) -> datetime:
    return datetime(y, m, d, hh, mm, 0, tzinfo=PARIS_TZ)


class Grid5000PolicyTests(unittest.TestCase):
    def test_daytime_job_crossing_19_00_before_17_00_is_rejected(self) -> None:
        # Mon 2026-12-14 15:57 requesting 08:00:00 (exact 4386189 failure mode)
        dec = validate_reservation(
            walltime="08:00:00",
            job_types=["day"],
            time_window="none",
            now=_paris(2026, 12, 14, 15, 57),
        )
        self.assertFalse(dec.ok)
        self.assertTrue(any("19_00" in r for r in dec.reasons))
        self.assertEqual(dec.max_legal_walltime, "03:03:00")

    def test_daytime_auto_clamp_trims_to_18_55(self) -> None:
        dec = validate_reservation(
            walltime="08:00:00",
            job_types=["day"],
            time_window="none",
            now=_paris(2026, 12, 14, 15, 57),
            auto_clamp_day=True,
        )
        self.assertTrue(dec.ok)
        self.assertTrue(dec.clamped)
        self.assertEqual(dec.walltime, "02:58:00")
        self.assertIn("18:55:00", dec.end_paris)

    def test_daytime_job_fitting_before_19_00_passes_with_day_type(self) -> None:
        # Tue 2026-12-15 10:30 requesting 02:00:00 under auto window -> adds -t day
        dec = validate_reservation(
            walltime="02:00:00",
            job_types=["deploy"],
            time_window="auto",
            now=_paris(2026, 12, 15, 10, 30),
        )
        self.assertTrue(dec.ok)
        self.assertEqual(dec.job_types, ["deploy", "day"])

    def test_after_17_00_crossing_19_00_is_allowed_under_policy_exception(self) -> None:
        # Mon 2026-12-14 18:45 requesting 02:00:00 (exact 4386453 bare-metal run)
        dec = validate_reservation(
            walltime="02:00:00",
            job_types=["deploy"],
            time_window="auto",
            now=_paris(2026, 12, 14, 18, 45),
        )
        self.assertTrue(dec.ok)
        self.assertEqual(dec.job_types, ["deploy"])
        self.assertTrue(any(">=17:00" in w for w in dec.warnings))

    def test_after_17_00_job_cannot_cross_next_day_09_00(self) -> None:
        # Mon 2026-12-14 21:00 requesting 13:00:00 -> Tue 10:00 (illegal!)
        dec = validate_reservation(
            walltime="13:00:00",
            job_types=["deploy"],
            time_window="auto",
            now=_paris(2026, 12, 14, 21, 0),
        )
        self.assertFalse(dec.ok)
        self.assertTrue(any("09_00" in r for r in dec.reasons))
        self.assertEqual(dec.max_legal_walltime, "12:00:00")

    def test_same_day_early_morning_crossing_09_00_is_allowed(self) -> None:
        # Tue 2026-12-15 08:00 requesting 02:00:00 -> Tue 10:00 (allowed, after 09:00 counts)
        dec = validate_reservation(
            walltime="02:00:00",
            job_types=["deploy"],
            time_window="auto",
            now=_paris(2026, 12, 15, 8, 0),
        )
        self.assertTrue(dec.ok)
        self.assertTrue(any("09:00" in w for w in dec.warnings))

    def test_night_job_submitted_during_daytime_rejected_unless_queued_opt_in(self) -> None:
        # Tue 2026-12-15 11:00 with job_type=["night"] and 12:00:00
        dec = validate_reservation(
            walltime="12:00:00",
            job_types=["night"],
            time_window="none",
            now=_paris(2026, 12, 15, 11, 0),
        )
        self.assertFalse(dec.ok)
        self.assertTrue(any("night_job_submitted_during_daytime" in r for r in dec.reasons))

        dec_q = validate_reservation(
            walltime="12:00:00",
            job_types=["night"],
            time_window="none",
            now=_paris(2026, 12, 15, 11, 0),
            allow_queued_window=True,
        )
        self.assertTrue(dec_q.ok)

    def test_night_job_at_19_00_for_12h_passes(self) -> None:
        dec = validate_reservation(
            walltime="12:00:00",
            job_types=["night"],
            time_window="none",
            now=_paris(2026, 12, 15, 19, 0),
        )
        self.assertTrue(dec.ok)

    def test_night_job_at_22_00_for_12h_rejected_crossing_09_00(self) -> None:
        dec = validate_reservation(
            walltime="12:00:00",
            job_types=["night"],
            time_window="none",
            now=_paris(2026, 12, 15, 22, 0),
        )
        self.assertFalse(dec.ok)
        self.assertEqual(dec.max_legal_walltime, "11:00:00")

    def test_weekend_long_job_above_14h_passes(self) -> None:
        # Sat 2026-12-19 10:00 requesting 24:00:00 -> Sun 10:00 (wholly inside weekend)
        dec = validate_reservation(
            walltime="24:00:00",
            job_types=["night"],
            time_window="none",
            now=_paris(2026, 12, 19, 10, 0),
        )
        self.assertTrue(dec.ok)

    def test_weekend_job_crossing_monday_09_00_is_rejected(self) -> None:
        # Sun 2026-12-20 20:00 requesting 14:00:00 -> Mon 10:00 (crosses Mon 09:00)
        dec = validate_reservation(
            walltime="14:00:00",
            job_types=["night"],
            time_window="none",
            now=_paris(2026, 12, 20, 20, 0),
        )
        self.assertFalse(dec.ok)
        self.assertEqual(dec.max_legal_walltime, "13:00:00")

    def test_over_14h_weekday_rejected(self) -> None:
        dec = validate_reservation(
            walltime="15:00:00",
            job_types=["deploy"],
            time_window="none",
            now=_paris(2026, 12, 15, 17, 30),
        )
        self.assertFalse(dec.ok)
        self.assertTrue(any("14h" in r for r in dec.reasons))

    def test_enoslib_toml_defaults_are_policy_safe(self) -> None:
        day_cfg = tomllib.loads(
            (DEPLOY_DIR / "cluster-enoslib-day" / "00-config.toml").read_text(
                encoding="utf-8"
            )
        )
        long_cfg = tomllib.loads(
            (DEPLOY_DIR / "cluster-enoslib" / "00-config.toml").read_text(
                encoding="utf-8"
            )
        )
        self.assertIn("day", day_cfg["g5k"]["job_type"])
        self.assertLessEqual(
            parse_walltime_seconds(day_cfg["g5k"]["duration"]), 4 * 3600
        )
        self.assertNotIn("night", long_cfg["g5k"].get("job_type", []))
        self.assertLessEqual(
            parse_walltime_seconds(long_cfg["g5k"]["duration"]), 14 * 3600
        )

    def test_baremetal_reserve_script_passes_bash_syntax(self) -> None:
        script_bytes = (
            (DEPLOY_DIR / "cluster-baremetal" / "01-reserve-and-kadeploy.sh")
            .read_bytes()
            .replace(b"\r\n", b"\n")
        )
        proc = subprocess.run(
            ["bash", "-n"],
            input=script_bytes,
            capture_output=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=proc.stderr.decode("utf-8", errors="replace"),
        )

    def test_cli_shell_output_for_baremetal_wrapper(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                str(DEPLOY_DIR / "g5k_policy.py"),
                "--walltime",
                "02:00:00",
                "--job-type",
                "deploy",
                "--window",
                "auto",
                "--now",
                "2026-12-15T10:30:00+01:00",
                "--shell",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertIn("POLICY_WALLTIME=02:00:00", proc.stdout)
        self.assertIn("POLICY_WALLTIME_SECONDS=7200", proc.stdout)
        self.assertIn("POLICY_OAR_TYPES='-t deploy -t day'", proc.stdout)


if __name__ == "__main__":
    unittest.main()
