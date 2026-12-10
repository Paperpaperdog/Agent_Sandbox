"""Offline validation helpers for Scenario A campaigns."""

from benchmark.validation.acceptance import AcceptanceResult, evaluate_run_dir
from benchmark.validation.gate import (
    FULL_CAMPAIGN_MODES,
    FULL_CAMPAIGN_PLATFORMS,
    GateCheckResult,
    verify_validation_gate,
)

__all__ = [
    "AcceptanceResult",
    "FULL_CAMPAIGN_MODES",
    "FULL_CAMPAIGN_PLATFORMS",
    "GateCheckResult",
    "evaluate_run_dir",
    "verify_validation_gate",
]
