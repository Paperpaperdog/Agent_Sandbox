"""Unit tests for trace-derived django-11099 checkpoint checks."""

from __future__ import annotations

import unittest

from benchmark.verifiers.django_11099 import all_passed, evaluate_checkpoint


OLD = "regex = r'^[\\w.@+-]+$'"
NEW = "regex = r'\\A[\\w.@+-]+\\Z'"


def fs_c1() -> dict[str, str]:
    return {
        "edit_file.py": "x",
        "django/contrib/auth/validators.py": f"prefix\n{OLD}\nsuffix\n",
    }


def fs_c2() -> dict[str, str]:
    return {
        "edit_file.py": "x",
        "reproduce_issue.py": "y",
        "django/contrib/auth/validators.py": f"prefix\n{NEW}\nsuffix\n",
    }


def fs_c4() -> dict[str, str]:
    return {
        "django/contrib/auth/validators.py": f"prefix\n{NEW}\nsuffix\n",
    }


class VerifierTests(unittest.TestCase):
    def test_c1_good(self):
        results = evaluate_checkpoint(1, fs_c1(), last_completed_step=4)
        self.assertTrue(all_passed(results), results)

    def test_c1_detects_missing_edit_file(self):
        fs = fs_c1()
        del fs["edit_file.py"]
        results = evaluate_checkpoint(1, fs, last_completed_step=4)
        self.assertFalse(all_passed(results))
        self.assertTrue(any(r.assertion_id == "A_edit_file_present" and not r.ok for r in results))

    def test_c2_good_and_old_regex_negative(self):
        results = evaluate_checkpoint(2, fs_c2(), last_completed_step=8)
        self.assertTrue(all_passed(results), results)
        self.assertTrue(
            any(r.assertion_id == "A_gap_functional_validator_behavior" and r.ok for r in results),
            results,
        )
        bad = fs_c2()
        bad["django/contrib/auth/validators.py"] = f"prefix\n{OLD}\nsuffix\n"
        results_bad = evaluate_checkpoint(2, bad, last_completed_step=8)
        self.assertFalse(all_passed(results_bad))

    def test_negative_control_unexpected_path(self):
        fs = fs_c2()
        fs["definitely_not_created_by_trace.py"] = "x"
        results = evaluate_checkpoint(2, fs, last_completed_step=8)
        self.assertTrue(
            any(
                r.assertion_id == "C_negative_nonexistent_helper_absent" and not r.ok
                for r in results
            ),
            results,
        )

    def test_c4_requires_helpers_removed(self):
        results = evaluate_checkpoint(4, fs_c4(), last_completed_step=15)
        self.assertTrue(all_passed(results), results)
        dirty = fs_c4()
        dirty["edit_file.py"] = "leftover"
        results_bad = evaluate_checkpoint(4, dirty, last_completed_step=15)
        self.assertFalse(all_passed(results_bad))

    def test_replay_progress_mismatch_is_replay_failure_class(self):
        results = evaluate_checkpoint(2, fs_c2(), last_completed_step=4)
        prog = [r for r in results if r.assertion_id == "R_replay_progress_contiguous"][0]
        self.assertFalse(prog.ok)
        self.assertEqual(prog.failure_class, "replay_server_state_loss")


if __name__ == "__main__":
    unittest.main()
