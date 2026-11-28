"""README code tour (2026-11-28): every relative link resolves to a real file
or directory, and the suite count stated in the README matches the published
eval results, so the tour cannot quietly go stale."""
from __future__ import annotations

import json
import pathlib
import re
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
README = (REPO / "README.md").read_text(encoding="utf-8")
WORDS = {5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine"}


class ReadmeTourTests(unittest.TestCase):
    def test_every_relative_link_exists(self):
        links = [l for l in re.findall(r"\]\(([^)#\s]+)\)", README) if not re.match(r"[a-z]+:", l)]
        self.assertGreaterEqual(len(links), 12)
        for rel in links:
            with self.subTest(link=rel):
                self.assertTrue((REPO / rel).exists(), f"README links to {rel}, which does not exist")

    def test_suite_count_matches_published_results(self):
        suites = len(json.loads((REPO / "agent/web/eval-results.json").read_text(encoding="utf-8"))["suites"])
        word = WORDS[suites]
        self.assertRegex(README.lower(), rf"\b{word}\b (eval suites|labelled suites|suites)")
        for n, w in WORDS.items():
            if n != suites:
                with self.subTest(stale=w):
                    self.assertNotRegex(README.lower(), rf"\b({w}|{n})\b[- ](eval )?suites?")

    def test_tour_has_its_parts(self):
        for heading in ("Code tour for reviewers", "Read in this order", "Decisions and trade-offs",
                        "Deliberately not built", "How it was built"):
            with self.subTest(part=heading):
                self.assertIn(heading, README)


if __name__ == "__main__":
    unittest.main()
