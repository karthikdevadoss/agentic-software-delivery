"""/build-story (2026-11-28): figures are computed, sources are labelled, links are real."""
from __future__ import annotations

import importlib.util
import json
import pathlib
import re
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
DATA = json.loads((REPO / "agent" / "web" / "build-story.json").read_text(encoding="utf-8"))
SRC = json.loads((REPO / "agent" / "build_story" / "source.json").read_text(encoding="utf-8"))
SERVER = (REPO / "agent" / "web_server.py").read_text(encoding="utf-8")
JS = (REPO / "agent" / "web" / "build-story.js").read_text(encoding="utf-8")


def _script():
    spec = importlib.util.spec_from_file_location("build_story_data", REPO / "scripts" / "build_story_data.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class BuildStoryTests(unittest.TestCase):
    def test_published_data_carries_the_current_curated_source(self):
        self.assertEqual(DATA["source"], SRC, "run: python scripts/build_story_data.py")

    def test_spend_totals_are_computed_not_typed(self):
        totals = _script().spend_totals(SRC["spend"])
        self.assertEqual(DATA["spend_totals"], totals)
        self.assertEqual(totals, {"subscriptions_usd_min": 810, "subscriptions_usd_max": 900})  # 3 x 3 x 90..100
        merged = SRC["github_merged_prs"]["count"]
        self.assertAlmostEqual(DATA["per_merged_pr_usd"]["min"], round(810 / merged, 2))

    def test_every_money_figure_names_its_source(self):
        for x in SRC["spend"]["subscriptions"] + SRC["spend"]["api_topups"]:
            with self.subTest(x=x.get("product") or x.get("what")):
                self.assertIn(x["source"], ("owner-entered", "documented incident", "measured"))
        self.assertIn("measured", SRC["claude_code_ledger"]["source"])
        self.assertIn("lower bound", SRC["claude_code_ledger"]["gaps"])

    def test_git_figures_come_from_git(self):
        g = DATA["git"]
        self.assertEqual(g["computed_from"], "git log / git ls-files on this commit")
        self.assertEqual(g["first_commit"], "2026-09-08")
        self.assertEqual(sum(w["commits"] for w in g["commits_by_week"]), g["commits"])

    def test_rework_links_are_real(self):
        for r in SRC["rework"]:
            with self.subTest(title=r["title"]):
                m = re.match(r"https://github\.com/karthikdevadoss/agentic-software-delivery/(pull/\d+|blob/master/(.+))$", r["link"])
                self.assertIsNotNone(m, r["link"])
                if m.group(2):
                    self.assertTrue((REPO / m.group(2)).exists(), m.group(2))
        self.assertTrue((REPO / SRC["spend"]["api_topups"][0]["evidence"]).exists())

    def test_route_and_safe_rendering(self):
        self.assertIn('Route("/build-story", build_story_page', SERVER)
        self.assertNotRegex(JS, r"innerHTML|outerHTML|insertAdjacentHTML|document\.write")


if __name__ == "__main__":
    unittest.main()
