"""Owner-only routes (2026-12-10 security fix).

Two blockers found in review, both confirmed reachable without the owner token
on the deployed site on 2026-12-10 (probes stopped at input validation; no
operation ran):
  1. Incident Triage "promote to production" (scenarios a, b, c) was gated only
     by the Customer App's ADMIN login, whose demo password is public.
  2. The durable workflow's start/decide/continue had no authorization, so any
     visitor could approve a change.
Also restricted: raw usage logs and per-session details.

Hermetic: TestClient against the real app; every underlying operation is
mocked, so nothing is cloned, committed, deployed or billed.
"""
from __future__ import annotations

import os
import unittest
from unittest import mock

from starlette.testclient import TestClient

import web_server as ws

OWNER = "owner-token-for-tests"

# path, method, the module function the handler would call
OWNER_ONLY = [
    ("/api/triage/scenario-a/promote", "post", (ws.triage_promotion, "promote_verified_candidate")),
    ("/api/triage/scenario-b/promote", "post", (ws.triage_promotion, "promote_verified_candidate")),
    ("/api/triage/scenario-c/promote", "post", (ws.triage_promotion, "promote_verified_candidate")),
    ("/api/workflow/start", "post", (ws.durable_workflow, "start_workflow")),
    ("/api/workflow/wf-1/decide", "post", (ws.durable_workflow, "resume_workflow")),
    ("/api/workflow/wf-1/continue", "post", (ws.durable_workflow, "continue_workflow")),
    ("/api/sessions", "get", (ws.sessions_data, "build_sessions_snapshot")),
    ("/api/sessions/history", "get", (ws.session_history, "list_sessions")),
    ("/api/sessions/history/some-session", "get", (ws.session_history, "get_session_detail")),
]
VERIFIED_RUN = "trainer-verified-1"

# Safe public demonstrations that must stay public.
STILL_PUBLIC_PAGES = ["/usage", "/triage", "/workbench", "/ai-usage", "/dashboard"]
STILL_PUBLIC_APIS = ["/api/budget", "/api/dashboard", "/api/trainer/assess",
                     "/api/triage/scenario-a/reproduce", "/api/standing-interview/status"]


class OwnerOnlyRoutesTest(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(ws.app)
        self.env = mock.patch.dict(os.environ, {"OWNER_API_TOKEN": OWNER})
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def _call(self, method, path, headers=None):
        body = {"username": "admin", "password": "Demo@123", "requirement": "x",
                "decision": "approve", "binding": "a" * 64}
        if method == "post":
            return self.client.post(path, json=body, headers=headers or {})
        return self.client.get(path, headers=headers or {})

    def test_every_route_is_marked_owner_only_in_the_route_table(self):
        endpoints = {getattr(r, "path", None): r.endpoint for r in ws.app.routes if hasattr(r, "endpoint")}
        for path in ("/api/triage/scenario-a/promote", "/api/triage/scenario-b/promote",
                     "/api/triage/scenario-c/promote", "/api/workflow/start",
                     "/api/workflow/{workflow_id}/decide", "/api/workflow/{workflow_id}/continue",
                     "/api/sessions", "/api/sessions/history"):
            with self.subTest(path=path):
                self.assertTrue(getattr(endpoints[path], "owner_only", False), path)

    def setUp_verified(self, value=VERIFIED_RUN, raises=False):
        kw = {"side_effect": RuntimeError("ledger down")} if raises else {"return_value": value}
        p = mock.patch.object(ws.session_history, "get_latest_verified_workbench_run_id", **kw)
        p.start()
        self.addCleanup(p.stop)

    def test_the_curated_verified_run_stays_public(self):
        """The Workbench's SEE A VERIFIED RUN link is a public demonstration."""
        self.setUp_verified()
        with mock.patch.object(ws.session_history, "get_session_detail", return_value={"ok": 1}) as op:
            r = self.client.get(f"/api/sessions/history/{VERIFIED_RUN}")
        self.assertEqual(r.status_code, 200)
        op.assert_called_once()

    def test_no_other_session_detail_is_public(self):
        self.setUp_verified()
        with mock.patch.object(ws.session_history, "get_session_detail") as op:
            r = self.client.get("/api/sessions/history/some-other-session")
        self.assertEqual(r.status_code, 401)
        op.assert_not_called()

    def test_session_detail_fails_closed_when_the_verified_run_is_unknown(self):
        for kw in ({"value": None}, {"raises": True}):
            with self.subTest(**kw), mock.patch.object(ws.session_history, "get_session_detail") as op:
                self.setUp_verified(**kw)
                r = self.client.get(f"/api/sessions/history/{VERIFIED_RUN}")
                self.assertEqual(r.status_code, 401)
                op.assert_not_called()

    def test_without_the_owner_token_nothing_runs(self):
        self.setUp_verified()
        for path, method, (module, fn) in OWNER_ONLY:
            for headers in ({}, {"X-Owner-Token": "wrong"}, {"Authorization": "Bearer wrong"}):
                with self.subTest(path=path, headers=headers), \
                        mock.patch.object(module, fn) as op:
                    r = self._call(method, path, headers)
                    self.assertEqual(r.status_code, 401, r.text[:200])
                    op.assert_not_called()

    def test_public_admin_demo_password_is_not_a_promotion_credential(self):
        with mock.patch.object(ws.triage_promotion, "promote_verified_candidate") as op:
            r = self.client.post("/api/triage/scenario-a/promote",
                                 json={"username": "admin", "password": "Demo@123"})
        self.assertEqual(r.status_code, 401)
        op.assert_not_called()

    def test_unset_owner_token_fails_closed(self):
        self.setUp_verified()
        with mock.patch.dict(os.environ, {"OWNER_API_TOKEN": ""}):
            for path, method, (module, fn) in OWNER_ONLY:
                with self.subTest(path=path), mock.patch.object(module, fn) as op:
                    r = self._call(method, path, {"X-Owner-Token": ""})
                    self.assertEqual(r.status_code, 401)
                    op.assert_not_called()

    def test_the_owner_still_gets_through(self):
        for path, method, (module, fn) in OWNER_ONLY:
            with self.subTest(path=path), mock.patch.object(module, fn, return_value={"status": "ok"}) as op:
                r = self._call(method, path, {"X-Owner-Token": OWNER})
                self.assertNotEqual(r.status_code, 401, r.text[:200])
                op.assert_called()

    def test_safe_public_demonstrations_stay_public(self):
        for path in STILL_PUBLIC_PAGES:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)
        endpoints = {getattr(r, "path", None): r.endpoint for r in ws.app.routes if hasattr(r, "endpoint")}
        for path in STILL_PUBLIC_APIS:
            with self.subTest(path=path):
                self.assertFalse(getattr(endpoints[path], "owner_only", False), path)

if __name__ == "__main__":
    unittest.main()
