"""Per-team keys and budgets (2026-11-29). Hermetic: a temporary SQLite budget
store and a fake Anthropic client; no network, no model, no cost."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import budget_store
import gateway_budget
import gateway_teams

POLICY = {
    "teams": {
        "alpha": {"description": "a", "daily_usd_cap": 1.0, "rate_limit_calls": 100, "rate_window_seconds": 60,
                  "allowed_models": ["claude-sonnet-5-5"], "allowed_purposes": ["HUMAN_EXPLANATION"]},
        "beta": {"description": "b", "daily_usd_cap": 1.0, "rate_limit_calls": 100, "rate_window_seconds": 60,
                 "allowed_models": ["claude-sonnet-5-5"], "allowed_purposes": ["HUMAN_EXPLANATION"]},
    }
}


class TeamTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        env = {"BUDGET_DB_PATH": str(Path(self.tmp) / "b.sqlite3"), "GATEWAY_DAILY_USD_CAP": "100",
               "GATEWAY_PER_REQUEST_USD_CAP": "100", "GATEWAY_RATE_LIMIT_CALLS": "1000",
               "ANTHROPIC_API_KEY": "sk-test-not-real"}
        p = mock.patch.dict(os.environ, env)
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("BUDGET_DATABASE_URL", None)
        os.environ.pop("LITELLM_PROXY_URL", None)
        self.use_policy(POLICY)

    def use_policy(self, policy):
        path = Path(self.tmp) / "teams.json"
        path.write_text(json.dumps(policy))
        p = mock.patch.object(gateway_teams, "POLICY_PATH", path)
        p.start()
        self.addCleanup(p.stop)
        gateway_teams._policies.cache_clear()
        self.addCleanup(gateway_teams._policies.cache_clear)

    def reserve(self, team, usd_tokens=1000, model="claude-sonnet-5-5", purpose="HUMAN_EXPLANATION"):
        # max_tokens drives the worst-case estimate: 1000 output tokens of Sonnet 5.5 = $0.01
        return gateway_budget.reserve("anthropic", model, "", "", usd_tokens, team=team, purpose=purpose)


class PolicyTests(TeamTestBase):
    def test_committed_policy_file_is_valid(self):
        real = json.loads((Path(__file__).resolve().parent / "gateway_teams.json").read_text())
        self.assertEqual(gateway_teams.validate(real), [])

    def test_validation_rejects_unpriced_models_and_zero_caps(self):
        bad = {"teams": {"x": {"daily_usd_cap": 0, "rate_limit_calls": 1, "rate_window_seconds": 60,
                               "allowed_models": ["made-up-model"], "allowed_purposes": []}}}
        problems = " | ".join(gateway_teams.validate(bad))
        self.assertIn("daily_usd_cap must be a positive number", problems)
        self.assertIn("no verified price", problems)
        self.assertIn("allowed_purposes must not be empty", problems)


class KeyTests(TeamTestBase):
    def test_only_a_hash_is_stored_and_the_key_resolves(self):
        key = gateway_teams.create_key("alpha", "ci")
        self.assertTrue(key.startswith("tk_"))
        raw = Path(os.environ["BUDGET_DB_PATH"]).read_bytes()
        self.assertNotIn(key.encode(), raw)
        self.assertEqual(gateway_teams.resolve(key), "alpha")

    def test_wrong_malformed_and_revoked_keys_are_refused(self):
        key = gateway_teams.create_key("alpha")
        for bad in (None, "", "tk_nope", "not-a-key", "tk_" + "x" * 300):
            with self.subTest(bad=bad):
                self.assertIsNone(gateway_teams.resolve(bad))
        self.assertTrue(gateway_teams.revoke(key))
        self.assertIsNone(gateway_teams.resolve(key))
        self.assertFalse(gateway_teams.revoke(key))

    def test_unknown_team_writes_nothing(self):
        with self.assertRaises(gateway_teams.TeamError):
            gateway_teams.create_key("nobody")
        self.assertEqual(gateway_teams.list_keys(), [])

    def test_list_shows_metadata_never_keys(self):
        key = gateway_teams.create_key("beta", "label")
        listed = gateway_teams.list_keys()
        self.assertEqual(listed[0]["team"], "beta")
        self.assertNotIn(key, json.dumps(listed))


class EnforcementTests(TeamTestBase):
    def test_model_purpose_and_unknown_team_are_refused(self):
        self.assertEqual(self.reserve("alpha", model="claude-sonnet-5")["status"], "MODEL_NOT_ALLOWED_FOR_TEAM")
        self.assertEqual(self.reserve("alpha", purpose="JD_REQUIREMENT_MATCHING")["status"],
                         "PURPOSE_NOT_ALLOWED_FOR_TEAM")
        self.assertEqual(self.reserve("nobody")["status"], "UNKNOWN_TEAM")

    def test_team_cap_is_enforced_and_teams_are_isolated(self):
        policy = json.loads(json.dumps(POLICY))
        policy["teams"]["alpha"]["daily_usd_cap"] = 0.05   # exactly five $0.01 reservations
        self.use_policy(policy)
        verdicts = [self.reserve("alpha") for _ in range(6)]
        self.assertEqual([v["allowed"] for v in verdicts], [True] * 5 + [False])
        self.assertEqual(verdicts[-1]["status"], "TEAM_DAILY_CAP_REACHED")
        self.assertTrue(self.reserve("beta")["allowed"], "beta must not be affected by alpha's spend")

    def test_platform_ceiling_still_applies_above_teams(self):
        with mock.patch.dict(os.environ, {"GATEWAY_DAILY_USD_CAP": "0.02"}):
            self.assertTrue(self.reserve("alpha")["allowed"])
            self.assertTrue(self.reserve("beta")["allowed"])
            refused = self.reserve("alpha")
        self.assertEqual(refused["status"], "DAILY_CAP_REACHED")

    def test_team_rate_limit(self):
        policy = json.loads(json.dumps(POLICY))
        policy["teams"]["alpha"]["rate_limit_calls"] = 2
        self.use_policy(policy)
        self.assertEqual([self.reserve("alpha")["allowed"] for _ in range(3)], [True, True, False])

    def test_settle_updates_platform_and_team_rows(self):
        v = self.reserve("alpha")
        self.assertIsInstance(v["reservation_id"], list)
        gateway_budget.settle(v["reservation_id"], 0.001)
        day = gateway_budget._today()
        with budget_store.transaction() as tx:
            self.assertAlmostEqual(tx.usd("team:alpha", day), 0.001)
            self.assertAlmostEqual(tx.usd("gateway", day), 0.001)
        self.assertAlmostEqual(gateway_budget.team_status()["teams"]["alpha"]["spent_or_reserved_usd"], 0.001)

    def test_twenty_racing_calls_cannot_overspend_a_team_cap(self):
        policy = json.loads(json.dumps(POLICY))
        policy["teams"]["alpha"]["daily_usd_cap"] = 0.05
        self.use_policy(policy)
        results, lock = [], threading.Lock()

        def go():
            r = self.reserve("alpha")
            with lock:
                results.append(r["allowed"])

        threads = [threading.Thread(target=go) for _ in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(results.count(True), 5)

    def test_no_team_keeps_todays_behaviour(self):
        v = gateway_budget.reserve("anthropic", "claude-sonnet-5", "", "", 1000)
        self.assertTrue(v["allowed"])
        self.assertIsInstance(v["reservation_id"], int)


def _fake_anthropic(calls):
    class FakeMessages:
        def create(self, **kw):
            calls.append(kw)
            return SimpleNamespace(content=[SimpleNamespace(type="text", text="ok")], stop_reason="end_turn",
                                   usage=SimpleNamespace(input_tokens=10, output_tokens=5,
                                                         cache_creation_input_tokens=0, cache_read_input_tokens=0))

    class FakeClient:
        def __init__(self, **kw):
            self.messages = FakeMessages()
    return FakeClient


class HttpTests(TeamTestBase):
    def setUp(self):
        super().setUp()
        from starlette.testclient import TestClient
        import web_server
        self.client = TestClient(web_server.app)
        p = mock.patch.dict(os.environ, {"OWNER_API_TOKEN": "owner-test-token"})
        p.start()
        self.addCleanup(p.stop)
        self.owner = {"X-Owner-Token": "owner-test-token"}

    def body(self, **kw):
        return {"purpose": "HUMAN_EXPLANATION", "message": "hi", "max_tokens": 50,
                "model": "claude-sonnet-5-5", **kw}

    def test_key_admin_is_owner_only(self):
        self.assertEqual(self.client.post("/api/gateway/keys", json={"team": "alpha"}).status_code, 403)
        self.assertEqual(self.client.get("/api/gateway/keys").status_code, 403)
        r = self.client.post("/api/gateway/keys", json={"team": "alpha", "label": "t"}, headers=self.owner)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["key"].startswith("tk_"))
        self.assertEqual(self.client.post("/api/gateway/keys", json={"team": "nobody"}, headers=self.owner).status_code, 400)

    def test_call_needs_a_valid_key(self):
        self.assertEqual(self.client.post("/api/gateway/v1/call", json=self.body()).status_code, 401)
        self.assertEqual(self.client.post("/api/gateway/v1/call", json=self.body(),
                                          headers={"X-Team-Key": "tk_wrong"}).status_code, 401)

    def test_successful_call_is_charged_to_the_team(self):
        key = gateway_teams.create_key("alpha")
        calls = []
        with mock.patch("anthropic.Anthropic", _fake_anthropic(calls)):
            r = self.client.post("/api/gateway/v1/call", json=self.body(), headers={"X-Team-Key": key})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((r.json()["team"], r.json()["text"]), ("alpha", "ok"))
        self.assertEqual(len(calls), 1)
        self.assertGreater(gateway_budget.team_status()["teams"]["alpha"]["calls_today"], 0)

    def test_refusals_never_reach_the_provider(self):
        key = gateway_teams.create_key("alpha")
        calls = []
        with mock.patch("anthropic.Anthropic", _fake_anthropic(calls)):
            bad_model = self.client.post("/api/gateway/v1/call", json=self.body(model="claude-sonnet-5"),
                                         headers={"X-Team-Key": key})
            bad_purpose = self.client.post("/api/gateway/v1/call", json=self.body(purpose="JD_REQUIREMENT_MATCHING"),
                                           headers={"X-Team-Key": key})
            bad_input = self.client.post("/api/gateway/v1/call", json=self.body(max_tokens=99999),
                                         headers={"X-Team-Key": key})
        self.assertEqual((bad_model.status_code, bad_purpose.status_code, bad_input.status_code), (403, 403, 400))
        self.assertEqual(calls, [])

    def test_team_cap_maps_to_429(self):
        policy = json.loads(json.dumps(POLICY))
        policy["teams"]["alpha"]["daily_usd_cap"] = 0.0001
        self.use_policy(policy)
        key = gateway_teams.create_key("alpha")
        with mock.patch("anthropic.Anthropic", _fake_anthropic([])):
            r = self.client.post("/api/gateway/v1/call", json=self.body(), headers={"X-Team-Key": key})
        self.assertEqual(r.status_code, 429, r.text)

    def test_budget_endpoint_shows_teams_without_keys(self):
        key = gateway_teams.create_key("alpha")
        r = self.client.get("/api/budget")
        self.assertIn("alpha", r.json()["gateway_teams"]["teams"])
        self.assertNotIn(key, r.text)


if __name__ == "__main__":
    unittest.main()
