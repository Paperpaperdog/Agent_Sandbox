"""Regression: shared Scenario A freeze YAML encodes Fast/Batch server-proxy pins."""

from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from benchmark.adapters.opensandbox_batch import OpenSandboxBatchAdapter
from benchmark.adapters.opensandbox_fast import OpenSandboxFastAdapter

REPO_ROOT = Path(__file__).resolve().parents[2]
SHARED_CONFIG = (
    REPO_ROOT / "benchmark" / "configs" / "scenario_a_ghcr_status_api_fast_nc_v1.yaml"
)
HISTORICAL_CONFIG = (
    REPO_ROOT / "benchmark" / "configs" / "scenario_a_ghcr_status_api.yaml"
)
EXPECTED_IMAGE = (
    "ghcr.io/natynaro/sweperf-django-11099@"
    "sha256:12fbe34d12085eeb7ea91a45a177f2aeb9b158167214c4dcb423af5e5c051f52"
)
EXPECTED_TRACE = (
    "67e2693cd6ca22c9b586ebf6668b55ee06a270c565055cd7e65e0ea0eaa89a2a"
)
EXPECTED_PROVENANCE = "ghcr_public_rebuilt_status_api_fast_nc_v1"


class SharedConfigFreezeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = yaml.safe_load(SHARED_CONFIG.read_text(encoding="utf-8"))

    def test_fast_proxy_true_batch_proxy_false(self) -> None:
        platform = self.cfg["platform"]
        self.assertIs(platform["opensandbox_fast"]["use_server_proxy"], True)
        self.assertIs(platform["opensandbox_batch"]["use_server_proxy"], False)

    def test_adapters_honor_yaml_without_proxy_env(self) -> None:
        """run.py passes platform_cfg kwargs; Fast must not require env override."""
        fast_cfg = dict(self.cfg["platform"]["opensandbox_fast"])
        batch_cfg = dict(self.cfg["platform"]["opensandbox_batch"])
        # Drop keys that are not constructor kwargs on the adapters.
        for cfg in (fast_cfg, batch_cfg):
            cfg.pop("namespace", None)
            cfg.pop("ready_timeout_s", None)
            cfg.pop("reclaim_timeout_s", None)
            cfg.pop("template_id", None)
        env = {
            k: v
            for k, v in os.environ.items()
            if k
            not in {
                "OPEN_SANDBOX_USE_SERVER_PROXY",
                "OPEN_SANDBOX_DOMAIN",
                "OPENSANDBOX_FAST_TEMPLATE_ID",
            }
        }
        with patch.dict(os.environ, env, clear=True):
            fast = OpenSandboxFastAdapter(
                template_id="tpl-freeze-test",
                domain=fast_cfg.get("domain", "localhost:8080"),
                system_namespace=fast_cfg.get(
                    "system_namespace", "opensandbox-system"
                ),
                use_server_proxy=bool(fast_cfg.get("use_server_proxy", False)),
                sdk=object(),
            )
            batch = OpenSandboxBatchAdapter(
                domain=batch_cfg.get("domain", "localhost:8080"),
                system_namespace=batch_cfg.get(
                    "system_namespace", "opensandbox-system"
                ),
                use_server_proxy=bool(batch_cfg.get("use_server_proxy", False)),
                sdk=object(),
            )
        self.assertTrue(fast.use_server_proxy)
        self.assertFalse(batch.use_server_proxy)

    def test_unified_image_provenance_and_frozen_workload_fields(self) -> None:
        self.assertEqual(self.cfg["provenance_label"], EXPECTED_PROVENANCE)
        wl = self.cfg["workload"]
        self.assertEqual(wl["image"], EXPECTED_IMAGE)
        self.assertEqual(wl["trace_sha256"], EXPECTED_TRACE)
        self.assertEqual(wl["expected_steps"], 15)
        self.assertEqual(wl["idle_gap_seconds"], 243)
        self.assertEqual(
            wl["container_command"],
            ["python3", "/status_api_shim.py", "/trace.json"],
        )
        resources = self.cfg["resources"]
        self.assertEqual(resources["cpu"], "2")
        self.assertEqual(resources["memory"], "4Gi")
        self.assertEqual(resources["disk"], "2Gi")

    def test_historical_6103c724_config_preserved(self) -> None:
        hist = yaml.safe_load(HISTORICAL_CONFIG.read_text(encoding="utf-8"))
        self.assertIn("6103c724", hist["workload"]["image"])
        self.assertNotEqual(hist["workload"]["image"], EXPECTED_IMAGE)
        self.assertEqual(hist["workload"]["trace_sha256"], EXPECTED_TRACE)
        self.assertIs(
            hist["platform"]["opensandbox_fast"]["use_server_proxy"], False
        )
        self.assertIs(
            hist["platform"]["opensandbox_batch"]["use_server_proxy"], False
        )


if __name__ == "__main__":
    unittest.main()
