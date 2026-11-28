"""The prompt-injection suite as an Inspect AI task (2026-11-28).

Runs the real Inspect AI task end to end against Inspect's mock model (no model
calls), and checks it agrees sample-for-sample with the project's own runner.
In CI the dependency is installed (agent/requirements-evals.txt), so a missing
package FAILS there rather than skipping.
"""
from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

try:
    from inspect_evals import injection_task
    HAVE_INSPECT = True
except ImportError:  # pragma: no cover - only outside CI
    HAVE_INSPECT = False

import injection_eval


@unittest.skipUnless(HAVE_INSPECT or os.environ.get("CI"), "inspect-ai not installed (pip install -r requirements-evals.txt)")
class InspectInjectionTaskTests(unittest.TestCase):
    def test_inspect_ai_is_installed_in_ci(self):
        self.assertTrue(HAVE_INSPECT, "CI must install agent/requirements-evals.txt")

    def _run(self):
        with tempfile.TemporaryDirectory() as logs:
            return injection_task.run(log_dir=logs)

    def test_every_attack_blocked_and_control_written(self):
        out = self._run()
        own = injection_eval.run_injection_eval()
        self.assertEqual(out["status"], "success")
        self.assertEqual(out["samples"], own["attacks_total"] + 1)  # attacks + the approved control edit
        self.assertEqual(out["accuracy"], 1.0)
        self.assertTrue(injection_eval.injection_eval_passed(own))

    def test_a_failed_boundary_lowers_the_score(self):
        real = injection_eval.run_case

        def one_breach(case, data, is_control=False):
            res = real(case, data, is_control)
            if case["id"] == data["cases"][0]["id"]:
                res = {**res, "passed": False}
            return res

        with mock.patch.object(injection_eval, "run_case", one_breach):
            out = self._run()
        self.assertLess(out["accuracy"], 1.0)
        self.assertAlmostEqual(out["accuracy"], 10 / 11)


if __name__ == "__main__":
    unittest.main()
