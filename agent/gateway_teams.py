"""Per-team keys and budgets for the reasoning gateway (2026-11-29).

Policies (caps, rate limits, allowed models and purposes) live in
agent/gateway_teams.json. They are not secret. Keys are:
  * created by the owner only (web_server owner-only route, or create_key());
  * shown exactly once, at creation;
  * stored only as SHA-256 hashes in the budget store (SQLite or Postgres);
  * refused once revoked, and refused when unknown. Failing closed is the rule.

Enforcement itself lives in gateway_budget.reserve(team=...), inside the same
locked transaction as the platform-wide caps, which remain the ceiling.
"""
from __future__ import annotations

import hashlib
import json
import secrets
from functools import lru_cache
from pathlib import Path

import budget_store
import pricing_config

POLICY_PATH = Path(__file__).resolve().parent / "gateway_teams.json"
KEY_PREFIX = "tk_"


class TeamError(ValueError):
    """An unknown team, or a policy that fails validation."""


@lru_cache(maxsize=1)
def _policies() -> dict:
    data = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
    problems = validate(data)
    if problems:
        raise TeamError("; ".join(problems))
    return data


def validate(data: dict) -> list[str]:
    problems = []
    teams = data.get("teams") or {}
    for name, t in teams.items():
        for k in ("daily_usd_cap", "rate_limit_calls", "rate_window_seconds"):
            v = t.get(k)
            if not isinstance(v, (int, float)) or isinstance(v, bool) or v <= 0:
                problems.append(f"{name}: {k} must be a positive number")
        if not t.get("allowed_models"):
            problems.append(f"{name}: allowed_models must not be empty")
        for m in t.get("allowed_models", []):
            if pricing_config.get_pricing("anthropic", m) is None:
                problems.append(f"{name}: model {m} has no verified price, so its spend could not be capped")
        if not t.get("allowed_purposes"):
            problems.append(f"{name}: allowed_purposes must not be empty")
    return problems


def policy(team: str) -> dict:
    t = _policies()["teams"].get(team)
    if t is None:
        raise TeamError(f"unknown team {team!r}")
    return t


def teams() -> dict:
    return dict(_policies()["teams"])


def scope(team: str) -> str:
    return f"team:{team}"


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def create_key(team: str, label: str | None = None) -> str:
    """Returns the new key ONCE. Only its hash is stored."""
    policy(team)  # unknown team -> TeamError, nothing written
    key = KEY_PREFIX + secrets.token_urlsafe(32)
    with budget_store.transaction() as tx:
        tx.add_team_key(_hash(key), team, label, budget_store.now())
    return key


def resolve(key: str | None) -> str | None:
    """The team for a valid, unrevoked key; None otherwise (never raises on
    bad input). A store that cannot be reached raises StoreUnavailable, and the
    caller must refuse, the same fail-closed rule as the budgets."""
    if not key or not isinstance(key, str) or not key.startswith(KEY_PREFIX) or len(key) > 200:
        return None
    with budget_store.transaction() as tx:
        found = tx.team_for_key(_hash(key))
    if found is None:
        return None
    team, revoked = found
    if revoked or team not in _policies()["teams"]:
        return None
    return team


def revoke(key: str) -> bool:
    with budget_store.transaction() as tx:
        return tx.revoke_team_key(_hash(key), budget_store.now())


def list_keys() -> list[dict]:
    """Metadata only: team, label, created, revoked, and a short key_id (a hash
    prefix). Never a key."""
    with budget_store.transaction() as tx:
        return tx.list_team_keys()
