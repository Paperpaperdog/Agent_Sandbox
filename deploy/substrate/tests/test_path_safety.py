"""Offline tests for Substrate checkout root and sync destination safety."""
from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path


HELPER = Path(__file__).resolve().parents[1] / "tools" / "path-safety.sh"


def run_helper(function: str, *args: str) -> subprocess.CompletedProcess[str]:
    quoted = " ".join(f"'{a}'" for a in args)
    script = f"""
set -euo pipefail
source '{HELPER}'
{function} {quoted}
"""
    return subprocess.run(
        ["bash", "-c", script],
        check=False,
        capture_output=True,
        text=True,
    )


class ResolveRepoRootTests(unittest.TestCase):
    def test_explicit_root_requires_go_mod(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            deploy = root / "deploy" / "substrate"
            deploy.mkdir(parents=True)
            result = run_helper("resolve_substrate_repo_root", str(deploy), str(root))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("go.mod", result.stderr)

            (root / "go.mod").write_text("module example\n", encoding="utf-8")
            result = run_helper("resolve_substrate_repo_root", str(deploy), str(root))
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout.strip(), str(root.resolve()))

    def test_two_parent_layout_without_explicit_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "substrate"
            deploy = root / "deploy" / "substrate"
            deploy.mkdir(parents=True)
            (root / "go.mod").write_text("module example\n", encoding="utf-8")
            result = run_helper("resolve_substrate_repo_root", str(deploy), "")
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout.strip(), str(root.resolve()))

    def test_ambiguous_layout_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            deploy = Path(tmp) / "deploy" / "substrate"
            deploy.mkdir(parents=True)
            result = run_helper("resolve_substrate_repo_root", str(deploy), "")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("cannot resolve", result.stderr)


class NormalizeSyncDestinationTests(unittest.TestCase):
    def test_checkout_root_is_rewritten_to_deploy_substrate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "substrate"
            root.mkdir()
            (root / "go.mod").write_text("module example\n", encoding="utf-8")
            result = run_helper("normalize_sync_destination", str(root))
            self.assertEqual(result.returncode, 0)
            self.assertEqual(
                result.stdout.strip(),
                str((root / "deploy" / "substrate").resolve()),
            )

    def test_explicit_deploy_substrate_path_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "substrate"
            dest = root / "deploy" / "substrate"
            dest.mkdir(parents=True)
            (root / "go.mod").write_text("module example\n", encoding="utf-8")
            result = run_helper("normalize_sync_destination", str(dest))
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout.strip(), str(dest.resolve()))

    def test_rejects_relative_and_unrelated_paths(self):
        result = run_helper("normalize_sync_destination", "relative/path")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("absolute path", result.stderr)

        with tempfile.TemporaryDirectory() as tmp:
            other = Path(tmp) / "not-substrate"
            other.mkdir()
            result = run_helper("normalize_sync_destination", str(other))
            self.assertNotEqual(result.returncode, 0)


class SyncDryRunTests(unittest.TestCase):
    def test_dry_run_does_not_copy_when_destination_missing(self):
        sync = Path(__file__).resolve().parents[1] / "sync-to-substrate.sh"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "substrate"
            root.mkdir()
            (root / "go.mod").write_text("module example\n", encoding="utf-8")
            dest = root / "deploy" / "substrate"
            result = subprocess.run(
                ["bash", str(sync), "--dry-run", str(root)],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Dry run only", result.stdout)
            self.assertFalse(dest.exists())


if __name__ == "__main__":
    unittest.main()
