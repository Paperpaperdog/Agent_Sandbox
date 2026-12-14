"""Regression tests for EnOSlib prepare / deploy-exit capture (OAR 4382249)."""

from __future__ import annotations

import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DAY = ROOT / "deploy" / "cluster-enoslib-day"
NIGHT = ROOT / "deploy" / "cluster-enoslib"
PREPARE_DAY = DAY / "02-prepare.sh"
PREPARE_NIGHT = NIGHT / "02-prepare.sh"
CAPTURE = DAY / "run_deploy_capture_exit.sh"


class EnoslibPrepareScriptTests(unittest.TestCase):
    def test_prepare_scripts_exist_and_match(self) -> None:
        self.assertTrue(PREPARE_DAY.is_file())
        self.assertTrue(PREPARE_NIGHT.is_file())
        self.assertEqual(
            PREPARE_DAY.read_text(),
            PREPARE_NIGHT.read_text(),
            "day and night 02-prepare.sh must stay in sync",
        )

    def test_cp_to_worker_uses_explicit_identity(self) -> None:
        text = PREPARE_DAY.read_text()
        self.assertIn("IdentitiesOnly=yes", text)
        self.assertIn("/root/.ssh/id_ed25519", text)
        self.assertIn("CP_TO_WORKER_SSH=", text)
        # Must not use bare nested ssh without -i (the 4382249 failure mode).
        self.assertNotRegex(
            text,
            r'ssh -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@\$\{worker\}',
        )
        self.assertIn("IdentitiesOnly yes", text)

    def test_prepare_mints_fresh_ephemeral_key(self) -> None:
        text = PREPARE_DAY.read_text()
        self.assertIn('rm -f "$EPHEMERAL_KEY"', text)
        self.assertIn("ssh-keygen -t ed25519", text)

    def test_prepare_retries_cp_to_worker(self) -> None:
        text = PREPARE_DAY.read_text()
        self.assertIn("attempt ${attempt}/5", text)
        self.assertIn("install_ephemeral_pubkey", text)

    def test_prepare_bash_syntax(self) -> None:
        subprocess.run(["bash", "-n", str(PREPARE_DAY)], check=True)


class DeployExitCaptureTests(unittest.TestCase):
    def test_capture_helper_records_nonzero_on_failure(self) -> None:
        self.assertTrue(CAPTURE.is_file())
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_deploy = td_path / "01-deploy.sh"
            fake_deploy.write_text("#!/bin/bash\necho boom >&2\nexit 42\n")
            fake_deploy.chmod(fake_deploy.stat().st_mode | stat.S_IEXEC)
            capture = td_path / "run_deploy_capture_exit.sh"
            capture.write_text(CAPTURE.read_text())
            capture.chmod(capture.stat().st_mode | stat.S_IEXEC)
            exit_file = td_path / "deploy.exit"
            log_file = td_path / "deploy.log"
            env = os.environ.copy()
            env["DEPLOY_EXIT_FILE"] = str(exit_file)
            env["DEPLOY_LOG_FILE"] = str(log_file)
            proc = subprocess.run(
                ["bash", str(capture)],
                cwd=str(td_path),
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 42)
            self.assertTrue(exit_file.is_file())
            self.assertEqual(exit_file.read_text().strip(), "42")
            self.assertIn("boom", log_file.read_text())

    def test_capture_helper_records_zero_on_success(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            fake_deploy = td_path / "01-deploy.sh"
            fake_deploy.write_text("#!/bin/bash\necho ok\nexit 0\n")
            fake_deploy.chmod(fake_deploy.stat().st_mode | stat.S_IEXEC)
            capture = td_path / "run_deploy_capture_exit.sh"
            capture.write_text(CAPTURE.read_text())
            capture.chmod(capture.stat().st_mode | stat.S_IEXEC)
            exit_file = td_path / "deploy.exit"
            env = os.environ.copy()
            env["DEPLOY_EXIT_FILE"] = str(exit_file)
            proc = subprocess.run(
                ["bash", str(capture)],
                cwd=str(td_path),
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(exit_file.read_text().strip(), "0")

    def test_capture_helper_bash_syntax(self) -> None:
        subprocess.run(["bash", "-n", str(CAPTURE)], check=True)


if __name__ == "__main__":
    unittest.main()
