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
    (r"YogaCRM|Tekdoors", "not in summaries or headlines"),  # home's approved experience paragraph is exempt, see below
    (r"deployed automatically, with no human approval", "Workbench needs a person's approval"),
    (r"no human approval", "Workbench needs a person's approval"),
    (r"Not in this portfolio|Honest gaps", "gap section"),
]

HEADLINE = "Software Engineer · Enterprise backend (Java, Spring Boot, AWS) · Applied AI"  # owner-approved 2026-11-29
# 2026-12-09 Owner brief (Interview Readiness cleanup, section 3): the home page
# heading. Interviewer and recruiters keep HEADLINE until the Owner decides.
HOME_HEADLINE = "Software Engineer | Enterprise Backend &amp; Applied AI"
# The one YogaCRM sentence the Owner approved for home's experience section
# (2026-12-09, section 3). Anything else naming YogaCRM is still banned.
APPROVED_YOGACRM_PARAGRAPH = (
    '<p class="yogacrm">My experience with YogaCRM also broadened my understanding of AI '
    'adoption beyond software development, particularly in sales, marketing, business '
    'workflows and product decisions.</p>')


class BannedWording(unittest.TestCase):
    def test_no_banned_phrase_on_any_public_surface(self):
        for name, path in PAGES.items():
            text = path.read_text(encoding="utf-8")
            if name == "home":
                self.assertEqual(text.count(APPROVED_YOGACRM_PARAGRAPH), 1,
                                 "home must carry the approved YogaCRM paragraph exactly once")
                text = text.replace(APPROVED_YOGACRM_PARAGRAPH, "")
            for pattern, why in BANNED:
                with self.subTest(surface=name, pattern=pattern):
                    self.assertIsNone(re.search(pattern, text, re.I), f"{name}: {why}")


class Headline(unittest.TestCase):
    def test_headline_on_home_interviewer_and_recruiters(self):
        home = (WEB / "home.html").read_text(encoding="utf-8")
        self.assertIn(f'<p class="role">{HOME_HEADLINE}</p>', home)
        self.assertIn("<title>Karthikeyan Devadoss — Software Engineer</title>", home)
        self.assertIn(f'<p class="iv-role">{HEADLINE}</p>',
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


class StandingInterviewNav(unittest.TestCase):
    def test_standing_interview_is_gated_in_the_more_menu(self):
        # 2026-12-09 Owner brief: Standing Interview returns under "More",
        # behind the existing fail-closed gate (shown only when the instance
        # reports a loaded corpus).
        nav = (WEB / "nav.js").read_text(encoding="utf-8")
        self.assertIn('{ href: "/standing-interview", label: "Standing Interview",\n'
                      '      requiresEndpoint: "/api/standing-interview/status", requiresKey: "loaded" }', nav)
        self.assertTrue((WEB / "standing-interview.html").is_file(),
                        "the page stays reachable by direct link")


if __name__ == "__main__":
    unittest.main()
