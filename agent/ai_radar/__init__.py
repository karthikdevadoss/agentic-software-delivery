"""AI radar (2026-11-28): what the platform uses, trials, assesses and holds.

The curated part is agent/ai_radar/radar.json. The automatic part is computed
here with no model call:
  * the version actually installed in THIS process (importlib.metadata), so
    production reports what production really runs;
  * the latest published version, from PyPI / npm, cached for 24 hours. A
    registry that cannot be reached leaves the field as unknown, never a guess;
  * whether each entry's last review is older than review_every_days, shown as
    "review due" rather than hidden.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.request
from datetime import date, datetime, timezone
from importlib import metadata
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
RADAR_PATH = HERE / "radar.json"
RINGS = ("adopt", "trial", "assess", "hold")
CACHE_SECONDS = 24 * 3600
_cache: dict = {}
_lock = threading.Lock()


def load(path: Path = RADAR_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def validate(data: dict, repo_root: Path = REPO_ROOT) -> list[str]:
    """Problems that would make the radar claim something the repo does not back."""
    problems, seen = [], set()
    for e in data["entries"]:
        eid = e.get("id", "?")
        if eid in seen:
            problems.append(f"{eid}: duplicate id")
        seen.add(eid)
        if e.get("ring") not in RINGS:
            problems.append(f"{eid}: ring must be one of {RINGS}")
        for path in e.get("evidence", []):
            if not (repo_root / path).exists():
                problems.append(f"{eid}: evidence {path} does not exist")
        if e.get("ring") in ("adopt", "trial") and not e.get("evidence"):
            problems.append(f"{eid}: {e['ring']} needs at least one evidence file")
        try:
            date.fromisoformat(e.get("last_reviewed", ""))
        except ValueError:
            problems.append(f"{eid}: last_reviewed must be YYYY-MM-DD")
    return problems


def installed_version(package: str | None) -> str | None:
    if not package:
        return None
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return None


def _fetch_json(url: str, timeout: float = 6.0) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "ai-radar/1 (+version check)"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed https registry URLs
        return json.loads(resp.read().decode("utf-8"))


def latest_version(entry: dict, fetch=_fetch_json, now=time.time) -> dict:
    """{"version", "source", "checked_at"}; version None when unreachable."""
    if entry.get("package"):
        key, url, src = f"pypi:{entry['package']}", f"https://pypi.org/pypi/{entry['package']}/json", "PyPI"
        pick = lambda d: d["info"]["version"]  # noqa: E731
    elif entry.get("npm"):
        key, url, src = f"npm:{entry['npm']}", f"https://registry.npmjs.org/{entry['npm']}/latest", "npm"
        pick = lambda d: d["version"]  # noqa: E731
    else:
        return {"version": None, "source": None, "checked_at": None}
    with _lock:
        hit = _cache.get(key)
        if hit and now() - hit["t"] < CACHE_SECONDS:
            return hit["v"]
    try:
        version = pick(fetch(url))
    except Exception:  # noqa: BLE001 - unreachable registry -> unknown, never a guess
        version = None
    value = {"version": version, "source": src,
             "checked_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")}
    with _lock:
        _cache[key] = {"t": now(), "v": value}
    return value


def view(data: dict | None = None, today: date | None = None, fetch=_fetch_json) -> dict:
    data = data or load()
    today = today or datetime.now(timezone.utc).date()
    every = data.get("review_every_days", 60)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=8) as pool:  # registry lookups in parallel; cached 24 h
        latests = list(pool.map(lambda e: latest_version(e, fetch=fetch), data["entries"]))
    entries = []
    for e, latest in zip(data["entries"], latests):
        running = installed_version(e.get("package"))
        age = (today - date.fromisoformat(e["last_reviewed"])).days
        entries.append({**e, "running": running, "latest": latest,
                        "behind": bool(running and latest["version"] and running != latest["version"]),
                        "review_age_days": age, "review_due": age > every})
    counts = {r: sum(1 for e in entries if e["ring"] == r) for r in RINGS}
    return {"rings": data["rings"], "review_every_days": every, "counts": counts, "entries": entries,
            "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
            "reviews_due": sum(1 for e in entries if e["review_due"])}
