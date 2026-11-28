"""AI radar (2026-11-28): the page may only claim what the repository backs.

Hermetic: registry lookups are replaced by a fake; no network, no model.
"""
from __future__ import annotations

import copy
import importlib.util
import pathlib
import unittest
from datetime import date

import ai_radar

REPO = pathlib.Path(__file__).resolve().parent.parent
SERVER = (REPO / "agent" / "web_server.py").read_text(encoding="utf-8")
JS = (REPO / "agent" / "web" / "ai-radar.js").read_text(encoding="utf-8")


def fake_fetch(url):
    if url.startswith("https://pypi.org/pypi/"):
        return {"info": {"version": "999.0.0"}}
    return {"version": "9.9.9"}


def broken_fetch(url):
    raise OSError("registry unreachable")


class RadarDataTests(unittest.TestCase):
    def test_committed_radar_is_valid(self):
        self.assertEqual(ai_radar.validate(ai_radar.load()), [])

    def test_validator_rejects_a_claim_without_evidence(self):
        data = copy.deepcopy(ai_radar.load())
        data["entries"][0]["evidence"] = ["agent/this_file_does_not_exist.py"]
        data["entries"].append({**data["entries"][1], "id": "new", "ring": "adopt", "evidence": []})
        data["entries"].append({**data["entries"][1], "id": "bad-ring", "ring": "maybe"})
        problems = " | ".join(ai_radar.validate(data))
        self.assertIn("does not exist", problems)
        self.assertIn("adopt needs at least one evidence file", problems)
        self.assertIn("ring must be one of", problems)

    def test_every_adopt_entry_has_real_evidence(self):
        for e in ai_radar.load()["entries"]:
            if e["ring"] == "adopt":
                with self.subTest(entry=e["id"]):
                    self.assertTrue(e["evidence"])
                    for p in e["evidence"]:
                        self.assertTrue((REPO / p).exists(), p)


class RadarViewTests(unittest.TestCase):
    def setUp(self):
        ai_radar._cache.clear()

    def test_behind_and_review_due_are_computed(self):
        data = copy.deepcopy(ai_radar.load())
        data["entries"][0]["last_reviewed"] = "2026-01-01"
        v = ai_radar.view(data, today=date(2026, 11, 28), fetch=fake_fetch)
        first = v["entries"][0]
        self.assertTrue(first["review_due"])
        self.assertEqual(v["reviews_due"], 1)
        langgraph = next(e for e in v["entries"] if e["id"] == "langgraph")
        if langgraph["running"]:  # installed here and in CI
            self.assertTrue(langgraph["behind"])
            self.assertEqual(langgraph["latest"]["version"], "999.0.0")

    def test_unreachable_registry_is_unknown_not_guessed(self):
        v = ai_radar.view(ai_radar.load(), fetch=broken_fetch)
        for e in v["entries"]:
            if e.get("package") or e.get("npm"):
                with self.subTest(entry=e["id"]):
                    self.assertIsNone(e["latest"]["version"])
                    self.assertFalse(e["behind"])

    def test_weekly_report_is_empty_when_nothing_to_do(self):
        spec = importlib.util.spec_from_file_location("ai_radar_check", REPO / "scripts" / "ai_radar_check.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        quiet = ai_radar.view(ai_radar.load(), fetch=broken_fetch)
        self.assertEqual(mod.report(quiet, []), "")
        ai_radar._cache.clear()
        busy = ai_radar.view(ai_radar.load(), fetch=fake_fetch)
        text = mod.report(busy, ["x: evidence y does not exist"])
        self.assertIn("Radar claims that no longer hold", text)


class RadarPageTests(unittest.TestCase):
    def test_routes_are_wired(self):
        self.assertIn('Route("/ai-radar", ai_radar_page', SERVER)
        self.assertIn('Route("/api/ai-radar", ai_radar_api', SERVER)

    def test_page_never_parses_data_as_markup(self):
        self.assertNotRegex(JS, r"innerHTML|outerHTML|insertAdjacentHTML|document\.write")


if __name__ == "__main__":
    unittest.main()
