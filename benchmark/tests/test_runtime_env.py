"""Tests for local benchmark runtime environment files."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from benchmark.runtime_env import (
    load_environment_file,
    parse_environment_file,
    require_opensandbox_credentials,
    shell_exports_for_missing,
)


class RuntimeEnvTests(unittest.TestCase):
    def test_parses_export_comments_and_quotes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "runtime.env"
            path.write_text(
                "# local values\n"
                "export OPEN_SANDBOX_DOMAIN='localhost:8080'\n"
                'OPEN_SANDBOX_API_KEY=\"secret-value\"\n'
                "OPENSANDBOX_FAST_TEMPLATE_ID=\n",
                encoding="utf-8",
            )
            values = parse_environment_file(path)

        self.assertEqual(values["OPEN_SANDBOX_DOMAIN"], "localhost:8080")
        self.assertEqual(values["OPEN_SANDBOX_API_KEY"], "secret-value")
        self.assertEqual(values["OPENSANDBOX_FAST_TEMPLATE_ID"], "")

    def test_existing_process_environment_wins(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "runtime.env"
            path.write_text(
                "OPEN_SANDBOX_API_KEY=file-secret\n",
                encoding="utf-8",
            )
            target = {"OPEN_SANDBOX_API_KEY": "process-secret"}
            load_environment_file(path, environ=target)

        self.assertEqual(target["OPEN_SANDBOX_API_KEY"], "process-secret")

    def test_rejects_unknown_variable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "runtime.env"
            path.write_text("OTHER_KEY=value\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "unsupported variable"):
                parse_environment_file(path)

    def test_rejects_orchestration_controls(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "runtime.env"
            path.write_text("GIT_SHA=abc123\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "orchestration variable GIT_SHA"):
                parse_environment_file(path)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "runtime.env"
            path.write_text("APPROVE_REPEATS=1\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "APPROVE_REPEATS"):
                parse_environment_file(path)

    def test_empty_process_value_allows_file_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "runtime.env"
            path.write_text("OPEN_SANDBOX_API_KEY=file-secret\n", encoding="utf-8")
            # Empty string is treated as missing by shell_exports_for_missing.
            exports = shell_exports_for_missing(
                path, environ={"OPEN_SANDBOX_API_KEY": ""}
            )
        self.assertIn("OPEN_SANDBOX_API_KEY='file-secret'", exports)

    def test_shell_exports_skip_already_set(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "runtime.env"
            path.write_text(
                "OPEN_SANDBOX_API_KEY=file-secret\n"
                "OPEN_SANDBOX_DOMAIN=file-domain\n",
                encoding="utf-8",
            )
            exports = shell_exports_for_missing(
                path,
                environ={"OPEN_SANDBOX_API_KEY": "process-secret"},
            )
        self.assertNotIn("API_KEY", exports)
        self.assertIn("OPEN_SANDBOX_DOMAIN='file-domain'", exports)

    def test_require_opensandbox_credentials_fail_closed(self) -> None:
        with self.assertRaisesRegex(ValueError, "OPEN_SANDBOX_API_KEY"):
            require_opensandbox_credentials(
                ["opensandbox_batch"],
                environ={"OPEN_SANDBOX_DOMAIN": "localhost:8080"},
            )
        # Non-OS platforms do not require credentials.
        require_opensandbox_credentials(["native_pod"], environ={})

    def test_require_credentials_does_not_echo_secrets(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            require_opensandbox_credentials(
                ["opensandbox_batch"],
                environ={
                    "OPEN_SANDBOX_API_KEY": "",
                    "OPEN_SANDBOX_DOMAIN": "localhost:8080",
                },
            )
        self.assertNotIn("secret", str(ctx.exception).lower())
        self.assertIn("OPEN_SANDBOX_API_KEY", str(ctx.exception))


class MatrixEnvFileHardeningTests(unittest.TestCase):
    def test_matrix_refuses_empty_opensandbox_key(self) -> None:
        import os
        import subprocess

        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / "runtime.env"
            env_file.write_text(
                "OPEN_SANDBOX_API_KEY=\nOPEN_SANDBOX_DOMAIN=localhost:8080\n",
                encoding="utf-8",
            )
            env = os.environ.copy()
            env["PYTHONPATH"] = str(root)
            env["REQUIRE_PRESERVE"] = "0"
            env["DRY_RUN"] = "1"
            env["ENV_FILE"] = str(env_file)
            env["PLATFORMS"] = "opensandbox_batch"
            env.pop("OPEN_SANDBOX_API_KEY", None)
            env.pop("OPEN_SANDBOX_DOMAIN", None)
            proc = subprocess.run(
                ["bash", str(root / "benchmark/scripts/run_controlled_matrix.sh"), "validation"],
                cwd=str(root),
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("OPEN_SANDBOX_API_KEY", proc.stderr)
        self.assertNotIn("replace-with", proc.stderr)

    def test_matrix_env_file_cannot_override_git_sha(self) -> None:
        import os
        import subprocess

        root = Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / "runtime.env"
            # Forbidden key must fail parse before any cell runs.
            env_file.write_text(
                "GIT_SHA=should-not-win\nOPEN_SANDBOX_DOMAIN=localhost:8080\n",
                encoding="utf-8",
            )
            env = os.environ.copy()
            env["PYTHONPATH"] = str(root)
            env["REQUIRE_PRESERVE"] = "0"
            env["DRY_RUN"] = "1"
            env["ENV_FILE"] = str(env_file)
            env["GIT_SHA"] = "process-sha"
            env["PLATFORMS"] = "native_pod"
            proc = subprocess.run(
                ["bash", str(root / "benchmark/scripts/run_controlled_matrix.sh"), "validation"],
                cwd=str(root),
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
        self.assertNotEqual(proc.returncode, 0)
        combined = proc.stderr + proc.stdout
        self.assertIn("GIT_SHA", combined)


if __name__ == "__main__":
    unittest.main()
