#!/usr/bin/env python3
"""Freshness check for docs/context/PROJECT_CONTEXT_INDEX.md (the platform map).

Zero-LLM and deterministic. Fails (exit 1) when:
  * a page or API family registered in agent/web_server.py is not mentioned
    in the map (a new capability was added without documenting it);
  * a package directory under agent/ is not mentioned;
  * a repository path written in backticks in the map does not exist
    (a capability was moved or removed and the map still points at it);
  * a backticked route in the map is not registered any more.

It does not judge whether the prose is right; it guarantees the map cannot
silently fall behind the inventory. Run: python scripts/platform_map_check.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAP = ROOT / "docs" / "context" / "PROJECT_CONTEXT_INDEX.md"
WEB_SERVER = ROOT / "agent" / "web_server.py"
IGNORED_PACKAGES = {"__pycache__", "web"}  # web/ holds the pages themselves
PATH_PREFIXES = ("agent/", "app/", "services/", "scripts/", "infra/", "docs/", "triage/", "django_admin/")


def route_families(source: str) -> set[str]:
    """'/api/triage/scenario-a/verify' -> '/api/triage'; '/kraken' -> '/kraken'.
    Static asset routes (with a file extension) are skipped."""
    fams = set()
    for path in re.findall(r'Route\("([^"]+)"', source):
        if path == "/":
            fams.add("/")
            continue
        parts = [p for p in path.split("/") if p]
        if "." in parts[-1] and "{" not in parts[-1]:
            continue
        fams.add("/" + "/".join(parts[:2]) if parts[0] == "api" else "/" + parts[0])
    return fams


def packages() -> set[str]:
    return {f"agent/{p.name}/" for p in (ROOT / "agent").iterdir()
            if p.is_dir() and p.name not in IGNORED_PACKAGES and not p.name.startswith(".")}


def mentioned(text: str, token: str) -> bool:
    if token == "/":
        return "`/`" in text
    return re.search(r"(?<![\w/.-])" + re.escape(token) + r"(?![\w-])", text) is not None


def check(text: str, families: set[str], pkgs: set[str], exists) -> list[str]:
    problems = [f"route family {f} is served by agent/web_server.py but not in the map"
                for f in sorted(families) if not mentioned(text, f)]
    problems += [f"package {p} exists but is not in the map" for p in sorted(pkgs) if not mentioned(text, p)]
    for tok in sorted(set(re.findall(r"`([^`\s]+)`", text))):
        if tok.startswith(PATH_PREFIXES) or tok in ("START_HERE.md", "README.md", "AGENTS.md", "CLAUDE.md"):
            if not exists(tok.rstrip("/")):
                problems.append(f"the map names {tok}, which does not exist")
        elif tok.startswith("/") and tok != "/":
            fam = route_families(f'Route("{tok}"')
            if fam and not fam <= families:
                problems.append(f"the map names route {tok}, which is not registered")
    return problems


def main() -> int:
    text = MAP.read_text(encoding="utf-8")
    problems = check(text, route_families(WEB_SERVER.read_text(encoding="utf-8")), packages(),
                     lambda rel: (ROOT / rel).exists())
    if problems:
        print("platform map is stale (docs/context/PROJECT_CONTEXT_INDEX.md):")
        for p in problems:
            print("  -", p)
        print("Update the map as part of the change; see CLAUDE.md durable-state rules.")
        return 1
    print("platform map OK: every route family and package is mentioned; every named path exists")
    return 0


if __name__ == "__main__":
    sys.exit(main())
