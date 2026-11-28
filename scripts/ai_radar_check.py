#!/usr/bin/env python3
"""Weekly AI radar check (2026-11-28). Zero model calls.

Prints a short Markdown report of what needs a decision:
  * packages where the installed version is behind the latest release;
  * radar entries whose last review is older than review_every_days;
  * radar validation problems (an evidence file that no longer exists).
Prints nothing and exits 0 when there is nothing to triage. Exits 1 on
validation problems, so a broken claim is visible in CI.

Used by .github/workflows/ai-radar.yml, which turns the report into one
GitHub issue labelled `ai-radar`; any AI agent then triages it (AGENTS.md §3).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "agent"))

import ai_radar  # noqa: E402

WATCH = [
    ("Anthropic release notes", "https://docs.claude.com/en/release-notes/overview"),
    ("Claude Code changelog", "https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md"),
    ("OpenAI API changelog", "https://developers.openai.com/api/docs/changelog"),
    ("MCP specification releases", "https://blog.modelcontextprotocol.io/"),
    ("OpenTelemetry GenAI conventions (moved to their own repository)", "https://opentelemetry.io/docs/specs/semconv/gen-ai/"),
]


def report(view: dict, problems: list[str]) -> str:
    behind = [e for e in view["entries"] if e["behind"]]
    due = [e for e in view["entries"] if e["review_due"]]
    if not (behind or due or problems):
        return ""
    lines = ["Automatic weekly check, no model involved. Triage as described in AGENTS.md section 3.", ""]
    if problems:
        lines += ["### Radar claims that no longer hold", *[f"- {p}" for p in problems], ""]
    if behind:
        lines += ["### Behind the latest release", "| Entry | Package | Running | Latest |", "| --- | --- | --- | --- |"]
        lines += [f"| {e['name']} | {e.get('package') or e.get('npm')} | {e['running']} | {e['latest']['version']} |"
                  for e in behind]
        lines.append("")
    if due:
        lines += [f"### Reviews due (older than {view['review_every_days']} days)",
                  *[f"- {e['name']} ({e['ring']}, last reviewed {e['last_reviewed']})" for e in due], ""]
    lines += ["### Also skim for new capabilities", *[f"- [{n}]({u})" for n, u in WATCH]]
    return "\n".join(lines) + "\n"


def main() -> int:
    data = ai_radar.load()
    problems = ai_radar.validate(data)
    text = report(ai_radar.view(data), problems)
    sys.stdout.write(text)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
