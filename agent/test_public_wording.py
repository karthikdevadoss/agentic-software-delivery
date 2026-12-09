"""Owner wording rules for the public pages and Standing Interview (2026-10-21).

Hermetic: reads the committed page sources and the Standing Interview module.
Every phrase below was removed on the Owner's instruction; this keeps it out.
"""
from __future__ import annotations

import pathlib
import re
import unittest

AGENT = pathlib.Path(__file__).resolve().parent
WEB = AGENT / "web"

PAGES = {
    "home": WEB / "home.html",
    "interviewer": WEB / "interviewer.html",
    "recruiters.html": WEB / "recruiters.html",
    "recruiters.js": WEB / "recruiters.js",
    "recruiters.json": WEB / "recruiters.json",
    "recruiters_source": AGENT / "recruiters_source.yaml",
    "workbench.html": WEB / "workbench.html",
    "workbench.js": WEB / "workbench.js",
    "standing_interview": AGENT / "standing_interview.py",
}

BANNED = [
    (r"Junior AI Architect", "retired headline"),
    (r"Senior Backend / Software Engineer", "retired headline"),
    (r"open to contract", "retired work-mode wording"),
    (r"since (mid-|July )2021", "wrong NRG start date"),
    (r"no formal AI-leadership title", "retired title wording"),
    (r"Wildau", "location must read Berlin, Germany"),
    (r"near Berlin", "location must read Berlin, Germany"),
    (r"Tekdoors", "not in summaries or headlines"),
    (r"deployed automatically, with no human approval", "Workbench needs a person's approval"),
    (r"no human approval", "Workbench needs a person's approval"),
    (r"Not in this portfolio|Honest gaps", "gap section"),
]

HEADLINE = "Software Engineer | Enterprise Backend & Applied AI"  # Owner-specified 2026-12-09
HEADLINE_HTML = HEADLINE.replace("&", "&amp;")
YOGACRM_SENTENCE = ("My experience with YogaCRM also broadened my understanding of AI adoption beyond "
                    "software development, particularly in sales, marketing, business workflows and product decisions.")


class BannedWording(unittest.TestCase):
    def test_no_banned_phrase_on_any_public_surface(self):
        for name, path in PAGES.items():
            text = path.read_text(encoding="utf-8")
            for pattern, why in BANNED:
                with self.subTest(surface=name, pattern=pattern):
                    self.assertIsNone(re.search(pattern, text, re.I), f"{name}: {why}")


class Headline(unittest.TestCase):
    def test_headline_on_home_interviewer_and_recruiters(self):
        home = (WEB / "home.html").read_text(encoding="utf-8")
        self.assertIn(f'<p class="role">{HEADLINE_HTML}</p>', home)
        self.assertIn(f"<title>Karthikeyan Devadoss — {HEADLINE_HTML}</title>", home)
        self.assertIn(f'<p class="iv-role">{HEADLINE_HTML}</p>',
                      (WEB / "interviewer.html").read_text(encoding="utf-8"))
        self.assertIn(f'headline: "{HEADLINE}"',
                      (AGENT / "recruiters_source.yaml").read_text(encoding="utf-8"))

    def test_location_is_berlin_germany(self):
        self.assertIn("Berlin, Germany", (WEB / "home.html").read_text(encoding="utf-8"))
        self.assertIn("Berlin, Germany", (WEB / "interviewer.html").read_text(encoding="utf-8"))


class WorkbenchApprovalWording(unittest.TestCase):
    def test_workbench_says_a_person_approves_first(self):
        html = (WEB / "workbench.html").read_text(encoding="utf-8")
        self.assertIn("A person approves before anything changes", html)


class YogaCrmMention(unittest.TestCase):
    def test_yogacrm_appears_only_as_the_specified_experience_sentence(self):
        """2026-12-09: the Owner added one YogaCRM sentence to the home page's
        experience section. It may not spread into headlines or other pages."""
        for name, path in PAGES.items():
            text = " ".join(path.read_text(encoding="utf-8").split())
            count = len(re.findall(r"YogaCRM", text))
            with self.subTest(surface=name):
                if name == "home":
                    self.assertEqual(count, 1)
                    self.assertIn(YOGACRM_SENTENCE, text)
                else:
                    self.assertEqual(count, 0)


class StandingInterviewNav(unittest.TestCase):
    def test_standing_interview_is_under_more_and_keeps_its_gate(self):
        # 2026-12-09 Owner-specified nav: Standing Interview is listed under
        # "More"; the BL-079 corpus gate still decides whether it shows.
        nav = (WEB / "nav.js").read_text(encoding="utf-8")
        self.assertIn('{ href: "/standing-interview", label: "Standing Interview",\n      requiresEndpoint: "/api/standing-interview/status"', nav)
        self.assertTrue((WEB / "standing-interview.html").is_file())


if __name__ == "__main__":
    unittest.main()
