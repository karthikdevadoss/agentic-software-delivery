#!/usr/bin/env python3
"""Build the data behind /build-story (2026-11-28). Zero model calls.

Git figures are computed here from the repository's real history (so the page
never carries a hand-typed count); curated inputs come from
agent/build_story/source.json. Output: agent/web/build-story.json.

Run from the repository root with full history (`git fetch --unshallow` on a
shallow clone):  python scripts/build_story_data.py
`--check` exits 1 if the committed JSON's curated part is out of date with
source.json, so CI can fail instead of the page drifting.
"""
from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SOURCE = REPO / "agent" / "build_story" / "source.json"
OUT = REPO / "agent" / "web" / "build-story.json"
LANGS = {"Python": (".py",), "Java": (".java",), "JavaScript": (".js",), "HTML/CSS": (".html", ".css"),
         "Docs (Markdown)": (".md",)}


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, check=True).stdout


def git_stats(branch: str = "HEAD") -> dict:
    days = [d for d in git("log", "--format=%ad", "--date=short", branch).split() if d]
    weeks = Counter(date.fromisoformat(d).strftime("%G-W%V") for d in days)
    files = [f for f in git("ls-files").splitlines() if "node_modules" not in f]
    lines = {}
    for lang, exts in LANGS.items():
        total = 0
        for f in files:
            if f.endswith(exts):
                try:
                    total += sum(1 for _ in open(REPO / f, encoding="utf-8", errors="ignore"))
                except OSError:
                    pass
        lines[lang] = total
    return {
        "first_commit": min(days) if days else None,
        "last_commit": max(days) if days else None,
        "commits": len(days),
        "active_days": len(set(days)),
        "commits_by_week": [{"week": w, "commits": n} for w, n in sorted(weeks.items())],
        "lines_by_language": lines,
        "test_files": sum(1 for f in files if Path(f).name.startswith("test_") and f.endswith(".py")
                          or f.endswith("Test.java") or f.endswith(".spec.js")),
        "doc_files": sum(1 for f in files if f.startswith("docs/")),
        "computed_from": "git log / git ls-files on this commit",
    }


def spend_totals(spend: dict) -> dict:
    lo = sum(s["usd_per_month_min"] * len(s["months"]) for s in spend["subscriptions"])
    hi = sum(s["usd_per_month_max"] * len(s["months"]) for s in spend["subscriptions"])
    return {"subscriptions_usd_min": lo, "subscriptions_usd_max": hi}


def build() -> dict:
    src = json.loads(SOURCE.read_text(encoding="utf-8"))
    stats = git_stats()
    totals = spend_totals(src["spend"])
    merged = src["github_merged_prs"]["count"]
    return {
        "source": src,
        "git": stats,
        "spend_totals": totals,
        "per_merged_pr_usd": {"min": round(totals["subscriptions_usd_min"] / merged, 2),
                              "max": round(totals["subscriptions_usd_max"] / merged, 2),
                              "basis": f"owner-entered subscriptions ÷ {merged} merged pull requests"},
    }


def main(argv: list[str]) -> int:
    data = build()
    if "--check" in argv:
        current = json.loads(OUT.read_text(encoding="utf-8"))
        return 0 if current.get("source") == data["source"] else 1
    OUT.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    g = data["git"]
    print(f"wrote {OUT.relative_to(REPO)}: {g['commits']} commits, {g['active_days']} days, "
          f"subscriptions ${data['spend_totals']['subscriptions_usd_min']}-{data['spend_totals']['subscriptions_usd_max']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
