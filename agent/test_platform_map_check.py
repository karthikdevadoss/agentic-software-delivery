"""The platform map (docs/context/PROJECT_CONTEXT_INDEX.md) must not fall behind
the real routes and packages (2026-11-29). Deterministic, no network."""
import importlib.util
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("platform_map_check", REPO / "scripts" / "platform_map_check.py")
pmc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pmc)


class PlatformMapCheckTests(unittest.TestCase):
    def test_the_committed_map_is_fresh(self):
        self.assertEqual(pmc.main(), 0)

    def test_route_families(self):
        src = 'Route("/"\nRoute("/api/triage/scenario-a/verify"\nRoute("/kraken"\nRoute("/learn.css"\nRoute("/traces/{run_id}"'
        self.assertEqual(pmc.route_families(src), {"/", "/api/triage", "/kraken", "/traces"})

    def test_a_new_undocumented_route_family_fails(self):
        problems = pmc.check("`/` `/kraken`", {"/", "/kraken", "/api/new-thing"}, set(), lambda p: True)
        self.assertEqual(problems, ["route family /api/new-thing is served by agent/web_server.py but not in the map"])

    def test_a_prefix_does_not_count_as_a_mention(self):
        # "/api/ai-usage" must not be satisfied by "/api/ai-usage-extra" or "/ai-usage" by "/api/ai-usage"
        problems = pmc.check("/api/ai-usage-extra", {"/ai-usage", "/api/ai-usage"}, set(), lambda p: True)
        self.assertEqual(len(problems), 2, problems)

    def test_an_undocumented_package_fails(self):
        problems = pmc.check("`/`", {"/"}, {"agent/new_pkg/"}, lambda p: True)
        self.assertIn("package agent/new_pkg/ exists but is not in the map", problems)

    def test_a_named_path_that_was_removed_fails(self):
        problems = pmc.check("`/` see `agent/gone.py`", {"/"}, set(), lambda p: False)
        self.assertEqual(problems, ["the map names agent/gone.py, which does not exist"])

    def test_a_named_route_that_was_removed_fails(self):
        problems = pmc.check("`/` and `/old-page`", {"/"}, set(), lambda p: True)
        self.assertEqual(problems, ["the map names route /old-page, which is not registered"])


if __name__ == "__main__":
    unittest.main()
