"""Offline tests for kubelet certificate feature-gate merging."""
import importlib.util
import unittest
from pathlib import Path

import yaml


MODULE_PATH = Path(__file__).resolve().parents[1] / "tools" / "render-kubelet-config.py"
spec = importlib.util.spec_from_file_location("render_kubelet_config", MODULE_PATH)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

MINIMAL = """apiVersion: kubelet.config.k8s.io/v1beta1
kind: KubeletConfiguration
cgroupDriver: systemd
"""


class KubeletRenderTests(unittest.TestCase):
    def test_adds_required_feature_gates(self):
        result = yaml.safe_load(module.render_config(MINIMAL))
        self.assertEqual(result["featureGates"]["PodCertificateRequest"], True)
        self.assertEqual(result["featureGates"]["ClusterTrustBundle"], True)
        self.assertEqual(result["featureGates"]["ClusterTrustBundleProjection"], True)
        self.assertEqual(result["cgroupDriver"], "systemd")

    def test_overrides_false_required_gates_and_keeps_others(self):
        content = MINIMAL + "featureGates:\n  OtherFeature: true\n  PodCertificateRequest: false\n"
        result = yaml.safe_load(module.render_config(content))
        self.assertTrue(result["featureGates"]["OtherFeature"])
        self.assertTrue(result["featureGates"]["PodCertificateRequest"])

    def test_idempotent(self):
        once = module.render_config(MINIMAL)
        self.assertEqual(once, module.render_config(once))

    def test_refuse_non_mapping(self):
        with self.assertRaises(ValueError):
            module.render_config("- just a list\n")


if __name__ == "__main__":
    unittest.main()
