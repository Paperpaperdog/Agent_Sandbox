"""Tests for local benchmark runtime environment files."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from benchmark.runtime_env import load_environment_file, parse_environment_file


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


if __name__ == "__main__":
    unittest.main()
