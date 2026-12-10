"""
Agentic Software Delivery — Control Plane (minimal browser UI backend).

This is OUR PRODUCT's control surface, kept deliberately separate from the
Customer application (the TARGET software the agent operates on) — this
server never touches the Customer app's own UI/port.

Reuses agent_loop.py/execution_tools.py exactly as committed — adds no new
agent capability, no new tool, no shell access. Zero new dependencies:
starlette/uvicorn/sse-starlette were already installed transitively (via
the mcp/fastembed packages).

CRITICAL invariant, unchanged from the CLI: approval lives here, in this
trusted-host backend process, never inside TOOL_SCHEMAS or dispatch. The
browser's Approve/Reject buttons call a plain HTTP endpoint (/decide) that
only a human clicking the page can reach — the model has no route to it,
exactly as with the CLI's input()-based prompt, just swapped for an HTTP
request instead of a keystroke.

Known limitation: one run at a time (execution_tools.set_approval_prompt
is a process-global hook). Fine for this single-operator local MVP; would
need a per-run approval registry for real concurrent multi-run use.

Run: python agent/web_server.py
Then open http://127.0.0.1:8420
"""

import asyncio
import dataclasses
import json
import os
import queue
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from sse_starlette.sse import EventSourceResponse

from main import get_api_key
from agent_loop import run_agent_loop
from execution_agent import EXECUTION_SYSTEM_PROMPT_SUFFIX
import dashboard_data
import demo_catalogue
import showcase_data
import interview_walkthrough_data
import ask_codebase
import functools
import budget_store  # noqa: F401  (durable counters, see agent/budget_store.py)
import github_knowledge
import gateway_budget
import litellm_route
import si_budget
import owner_auth
import triage_budget
import standing_interview
import durable_workflow
import jd_match
import demo_execution
import estimation
import triage_execution
import triage_promotion
import event_ledger
import execution_tools
import ai_intelligence
import learn_pdf
import learn_tree
import metrics
import tracing
import pricing_config
import risk_policy
import session_history
import sessions_data
import write_tools
import applications_apply_queue

WEB_DIR = Path(__file__).resolve().parent / "web"

# Sprint 14 (2026-09-29, Owner decision): Learn and JD Match are useful
# personal tools but are not part of the recruiter-facing public deployment.
# Rather than delete working features, their routes are registered only when
# this flag is set. It is deliberately OPT-IN: production sets nothing, so the
# public surface 404s, and no future deploy can re-expose them by accident.
# Tests that need those routes set PRIVATE_SURFACES_ENABLED explicitly.
PRIVATE_SURFACES_ENABLED = os.environ.get("PRIVATE_SURFACES_ENABLED", "").strip().lower() in (
    "1", "true", "yes", "on",
)

# Automation Sprint 11: owner-facing Applications Review at /applications.
# Gated by query ?k=<token>. Default token is for local tests only; production
# must set APPLICATIONS_REVIEW_TOKEN (live value lives in DEVADOSS
# storage/personal/CONTACT.md — never in public HTML). Without the key the
# handlers return a plain 404 with no hint. Not linked from public nav.
DEFAULT_APPLICATIONS_REVIEW_TOKEN = "local-test-applications-review"
APPLICATIONS_REVIEW_TOKEN = (
    os.environ.get("APPLICATIONS_REVIEW_TOKEN", DEFAULT_APPLICATIONS_REVIEW_TOKEN).strip()
    or DEFAULT_APPLICATIONS_REVIEW_TOKEN
)
APPLICATIONS_PDF_DIR = WEB_DIR / "applications_pdf"


def _applications_review_authorized(request: Request) -> bool:
    provided = request.query_params.get("k") or ""
    expected = APPLICATIONS_REVIEW_TOKEN
    if not provided or not expected:
        return False
    # secrets.compare_digest requires equal-length str in some versions; pad-safe:
    try:
        return secrets.compare_digest(provided, expected)
    except (TypeError, ValueError):
        return False
REPO_ROOT = Path(__file__).resolve().parent.parent
APP_DIR = REPO_ROOT / "app"
RUN_HISTORY_PATH = Path(__file__).resolve().parent / "web_run_history.jsonl"
PUBLIC_CUSTOMER_APP_URL = "https://agentic-delivery-customer-app-production.up.railway.app/"
RAILWAY_SERVICE_NAME = "agentic-delivery-customer-app"

# The one real application every Workbench requirement targets. Exposed via
# GET /api/target-app so the frontend never hardcodes a second copy of this
# URL that could drift from the one actually used for deploy/verification
# above.
TARGET_APPLICATION = {
    "name": "Customer App",
    "url": PUBLIC_CUSTOMER_APP_URL,
    "environment": "Production Demo",
    "description": "This is the live demo application your requirement will modify.",
}

# Maps a real tool name to a real, honest stage label — never fabricated,
# only ever shown when the corresponding tool is actually called.
STAGE_LABELS = {
    "list_repository_files": "REPOSITORY INVESTIGATION",
    "read_file": "REPOSITORY INVESTIGATION",
    "search_code": "REPOSITORY INVESTIGATION",
    "semantic_repository_search": "RAG / CONTEXT RETRIEVAL",
    "propose_source_change": "PROPOSING CHANGE",
    "apply_approved_source_change": "APPLYING CHANGE",
    "run_controlled_compile": "BUILDING",
    "run_controlled_tests": "TESTING",
}

# The single authoritative list of run.status values that mean "this run
# is done, no further events will ever arrive." Every consumer that needs
# to know whether a run is finished (SSE delivery, this module's own
# terminal checks) must go through _run_is_terminal()/this set rather
# than re-deriving its own list — that duplication is exactly what let
# NO_CHANGE_NEEDED be added as a real run.status value (see the
# "PROPOSING CHANGE"/"BUILDING"/etc. in-progress stages above) without
# stream_events() ever finding out, leaving completed runs' SSE streams
# open forever. If you add a new terminal run.status anywhere in this
# file, add it here in the same change.
TERMINAL_RUN_STATES = frozenset({"COMPLETED", "FAILED", "NO_CHANGE_NEEDED", "DEPLOYMENT_STATUS_UNKNOWN"})

# Every non-terminal run.status value actually used anywhere in this file
# (docs/INTELLIGENCE_PLACEMENT_V3.md's Phase 1 audit, MEDIUM-HIGH finding:
# before this, run.status was a plain string set directly at ~30 call
# sites with nothing validating it). Kept in the same file, next to
# TERMINAL_RUN_STATES, for the same reason that set's own comment gives:
# a new status value must be added here in the same change that
# introduces it, not discovered later by its absence.
NON_TERMINAL_RUN_STATES = frozenset({
    "UNDERSTANDING REQUIREMENT",
    "PLANNING",
    "REPOSITORY INVESTIGATION",
    "RAG / CONTEXT RETRIEVAL",
    "PROPOSING CHANGE",
    "WAITING FOR HUMAN APPROVAL",
    "APPLYING CHANGE",
    "BUILDING",
    "TESTING",
    "COMMITTING",
    "PUSHING",
    "DEPLOYING",
    "VERIFYING PRODUCTION",
})
KNOWN_RUN_STATES = NON_TERMINAL_RUN_STATES | TERMINAL_RUN_STATES


def _run_is_terminal(run: "Run") -> bool:
    return run.status in TERMINAL_RUN_STATES


def _decide_deployment_outcome(production_reachable: bool, deploy_explicit_failure: bool, content_verified: bool) -> str:
    """The one place a trainer deploy's outcome is decided.

    Real incident (run trainer-7769757e, 2026-09-10): Workbench reported
    'Deployment: VERIFIED (HTTP 200)' and claimed the footer changed to
    the requested text, but the real Customer App still showed the OLD
    footer. Root cause: this function previously treated HTTP 200 alone
    ("production_verified") as sufficient — the deploy's own
    `content_changed_from_baseline` field was already `false` at the
    time, but nothing gated on it. Deployment transport success (a
    reachable server) is NOT the same as software-change success (the
    requested observable effect actually being live).

    COMPLETED now requires BOTH: the server is reachable (HTTP 200) AND
    the specific requested content is verified present in the fetched
    HTML (content_verified — see run.trainer_expected_content). Reachable
    with the requested content confirmed absent is a genuine, CONFIRMED
    negative result — FAILED, not an ambiguous unknown. Only when
    production itself could not be reached at all does genuine
    uncertainty (DEPLOYMENT_STATUS_UNKNOWN) apply."""
    if production_reachable and content_verified:
        return "COMPLETED"
    if production_reachable and not content_verified:
        return "FAILED"
    if deploy_explicit_failure:
        return "FAILED"
    return "DEPLOYMENT_STATUS_UNKNOWN"


API_KEY = None
RUNS = {}
_CURRENT_RUN_ID = None  # process-global: metrics.py is single-run-at-a-time (see its own docstring)

# JOB-SEARCH P0 (2026-09-12): the public trainer demo can trigger a real
# git commit + push + Railway deploy against the real Customer App. Before
# this, nothing prevented two simultaneous public submissions from racing
# on the same repository working tree and the same deployment — a real
# safety gap, not a hypothetical one, once /workbench became recruiter-
# reachable. _RUN_LOCK guards a synchronous reserve-then-release of
# _CURRENT_RUN_ID so at most one trainer (or control-plane) run can ever
# be in flight at a time; the slot is reserved in the request handler
# itself, before the background thread even starts, closing the race
# window a thread-internal-only check would leave open.
_RUN_LOCK = threading.Lock()
# A short mandatory gap after a trainer run finishes, before the next one
# may start — cheap, deterministic abuse/cost protection (a recruiter
# rapid-double-clicking submit, or a scripted retry loop) additional to
# the one-at-a-time lock above, which only prevents true overlap.
TRAINER_COOLDOWN_SECONDS = 20
_LAST_TRAINER_RUN_FINISHED_AT = 0.0
# Hard input-length cap, checked BEFORE risk_policy.classify's word-based
# heuristic — defense in depth against a recruiter (or a scripted abuser)
# pasting a very large block of text to spike model-call cost before the
# complexity heuristic would otherwise catch it.
TRAINER_REQUIREMENT_MAX_CHARS = 400


def _reserve_run_slot(run_id: str) -> bool:
    """Atomically reserve the single global run slot. Returns True if this
    call reserved it (caller must eventually clear it), False if another
    run is already in flight."""
    global _CURRENT_RUN_ID
    with _RUN_LOCK:
        if _CURRENT_RUN_ID is not None:
            return False
        _CURRENT_RUN_ID = run_id
        return True


def _release_run_slot() -> None:
    global _CURRENT_RUN_ID
    with _RUN_LOCK:
        _CURRENT_RUN_ID = None


def _run_source(run_id: str) -> str:
    """Honest provenance tag derived from this codebase's own existing
    run_id naming convention (mock-/trainer-/plain hex) — not a new
    concept, just carried into the event ledger's `source` field."""
    if run_id.startswith("mock-"):
        return "workbench_mock"
    if run_id.startswith("trainer-"):
        return "workbench_trainer"
    return "workbench"


def _current_git_commit():
    """Real source git commit BEFORE the run (Section 10's reproducibility
    manifest) — a genuine subprocess call, not a cached/guessed value."""
    ok, out = _run_controlled(["git", "rev-parse", "--short", "HEAD"], REPO_ROOT, 10)
    return out.strip() if ok else None


_STAGE_TO_CANONICAL_TYPE = {
    "COMPLETED": "stage_completed",
    "FAILED": "run_failed",
    "NO_CHANGE_NEEDED": "run_no_change",
    "DEPLOYMENT_STATUS_UNKNOWN": "deployment_status_unknown",
}


def _canonical_event_type(internal_type: str, data: dict) -> str:
    """Maps this file's actual internal Run.emit() event types onto the
    canonical taxonomy (CLAUDE.md's event-ledger Section 3). Only maps
    events genuinely emitted today — nothing here is invented to fill out
    the taxonomy."""
    if internal_type == "stage":
        return _STAGE_TO_CANONICAL_TYPE.get(data.get("stage"), "stage_started")
    if internal_type == "tool_result":
        return "tool_call_completed" if data.get("success") else "tool_call_failed"
    if internal_type == "final_result":
        return "run_completed"
    if internal_type == "usage_summary":
        return "run_usage_summary"
    if internal_type == "repository_workspace_check":
        return "repository_workspace_check"
    if internal_type == "deployment":
        if data.get("verified"):
            return "deployment_completed"
        return "deployment_failed" if data.get("railway_cli_reported_failure") else "deployment_status"
    return {
        "tool_call": "tool_call_started",
        "proposal": "change_proposed",
        "approval_decision": "authorization_decision",
        "risk_assessment": "risk_assessment",
        "commit": "commit_created",
        "no_change_needed": "run_no_change",
        "error": "error",
    }.get(internal_type, internal_type)


def _record_ledger_event(run: "Run", internal_type: str, data: dict) -> None:
    """Write-through bridge: every Run.emit() call also durably persists to
    the event ledger immediately, not batched to run-end. Never affects
    run.events/run.status either way — event_ledger.record_event() itself
    never raises (falls back to the local spool on any failure).

    Real incident: 'usage_summary' events only ever wrote their real
    provider/model/token data into the JSONB `payload` column, never the
    dedicated provider/model/input_tokens/output_tokens/cache_*
    columns — so any query selecting those columns directly (e.g.
    event_ledger.get_recent_events(), used by the Usage page's own
    'Event Ledger (live)' section) saw NULL for exactly the rows that
    actually had real cost data. Populate the real columns for this
    event type so it's queryable the same way 'model_usage' events
    already are. cost_usd/pricing_version were the one pair still left
    JSON-only after that fix (same bug class, found later) — now
    populated as real columns too, via event_ledger.get_usage_economics()'s
    matching COALESCE read path."""
    usage = data if internal_type == "usage_summary" and data.get("captured") else {}
    event_ledger.record_event(
        _canonical_event_type(internal_type, data),
        run_id=run.id,
        source=_run_source(run.id),
        service="web_server",
        environment="local",
        git_commit=run.git_commit_before,
        status=run.status,
        stage=data.get("stage") if internal_type == "stage" else None,
        tool_name=data.get("tool"),
        duration_ms=data.get("duration_ms") if internal_type != "usage_summary" else (data.get("elapsed_seconds") or 0) * 1000,
        provider=usage.get("provider"),
        model=usage.get("model"),
        input_tokens=usage.get("input_tokens"),
        output_tokens=usage.get("output_tokens"),
        cache_read_tokens=usage.get("cache_read_tokens"),
        cache_write_tokens=usage.get("cache_write_tokens"),
        cost_usd=usage.get("cost_usd"),
        pricing_version=usage.get("pricing_version"),
        training_eligibility=event_ledger.TRAINING_ALLOWED_AFTER_REDACTION,
        payload=data,
    )


def _on_model_usage(usage_event: dict) -> None:
    """Bridges metrics.py's real Anthropic API usage into the ledger the
    moment it's recorded (see metrics.set_usage_sink). Correlated via
    _CURRENT_RUN_ID because metrics.py is itself process-global/
    single-run-at-a-time (see its own module docstring) — not a new
    limitation introduced here."""
    event_ledger.record_event(
        "model_usage",
        run_id=_CURRENT_RUN_ID,
        source=_run_source(_CURRENT_RUN_ID) if _CURRENT_RUN_ID else None,
        service="web_server",
        environment="local",
        provider=usage_event["provider"],
        model=usage_event["model"],
        input_tokens=usage_event["input_tokens"],
        output_tokens=usage_event["output_tokens"],
        cache_read_tokens=usage_event.get("cache_read_input_tokens"),
        cache_write_tokens=usage_event.get("cache_creation_input_tokens"),
        training_eligibility=event_ledger.OPERATIONS_ONLY,
    )


metrics.set_usage_sink(_on_model_usage)


class Run:
    def __init__(self, run_id: str, requirement: str):
        self.id = run_id
        self.requirement = requirement
        self.status = None
        self.set_status("UNDERSTANDING REQUIREMENT")
        self.events = []
        self.result_text = None
        self.pending_approvals = {}
        self.trainer_changed_path = None  # set by _trainer_approval_prompt_factory
        self.trainer_expected_content = None  # set by _trainer_approval_prompt_factory
        self.trainer_usage_start_index = 0  # set by the trainer route before the thread starts
        self.git_commit_before = _current_git_commit()
        self._lock = threading.Lock()
        event_ledger.record_event(
            "run_started", run_id=self.id, source=_run_source(self.id),
            service="web_server", environment="local", git_commit=self.git_commit_before,
            status=self.status, training_eligibility=event_ledger.TRAINING_ALLOWED_AFTER_REDACTION,
            payload={"requirement": requirement},
        )

    def set_status(self, new_status: str) -> None:
        """The single sanctioned way to change a run's status (Phase 1
        audit, MEDIUM-HIGH finding). Raises ValueError on an unrecognized
        status string -- the real gap this closes: previously self.status
        was set directly at every call site with nothing to catch a
        typo'd or unenumerated value.

        Deliberately validates only that the TARGET state is known, not
        the full transition graph: this is the live, working, core
        Workbench/Triage execution engine, and a run can legitimately
        fail from almost any stage. A hand-built strict transition table
        risks rejecting a real call path this audit didn't fully
        enumerate and raising inside a real live run -- a false positive
        far more costly here than the false negative of not also
        validating transition order. If a stricter VALID_TRANSITIONS
        graph is wanted later, build it additively on top of this, once
        every real transition has been observed with confidence."""
        if new_status not in KNOWN_RUN_STATES:
            raise ValueError(
                f"Unrecognized run status {new_status!r} -- add it to "
                f"NON_TERMINAL_RUN_STATES or TERMINAL_RUN_STATES in the "
                f"same change that introduces it"
            )
        self.status = new_status

    def emit(self, event_type: str, data: dict) -> None:
        with self._lock:
            self.events.append({"type": event_type, "ts": time.time(), **data})
        _record_ledger_event(self, event_type, data)

    def events_from(self, index: int):
        with self._lock:
            return list(self.events[index:]), len(self.events)


def _safe_input_summary(name: str, tool_input: dict) -> str:
    tool_input = tool_input or {}
    if name == "read_file":
        return tool_input.get("path", "")
    if name == "list_repository_files":
        return tool_input.get("directory", ".")
    if name in ("search_code", "semantic_repository_search"):
        return tool_input.get("query", "")
    if name == "propose_source_change":
        return tool_input.get("path", "")
    if name == "apply_approved_source_change":
        return tool_input.get("edit_id", "")
    return ""


VERIFICATION_TOOLS = {"run_controlled_compile", "run_controlled_tests"}
MAX_SUMMARY_CHARS = 600


def _bounded_summary(result_text: str) -> str:
    """A short, real excerpt of actual compile/test output — not a fake
    metric, not a parsed test count (Maven's own text format isn't reliable
    enough to parse into invented pass/fail counts). Tail-biased: real
    Maven failures are almost always reported near the end of the output."""
    text = result_text or ""
    if len(text) <= MAX_SUMMARY_CHARS:
        return text
    return "...\n" + text[-MAX_SUMMARY_CHARS:]


def _build_usage_summary(usage_start_index: int) -> dict:
    """ACTUAL (never estimated) AI usage for exactly the model calls made
    during this run's window — same slicing convention already used by
    _persist_run_history: metrics.py is process-global/single-run-at-a-time
    (see its own docstring), so a run's own usage is everything recorded
    after its own start index. Returns {'captured': False} — never
    fabricated zeros — when no real API call happened in that window (e.g.
    a run failed before ever reaching the model)."""
    events = metrics.get_model_usage_events()[usage_start_index:]
    if not events:
        return {"captured": False}
    provider, model = events[0]["provider"], events[0]["model"]
    input_tokens = sum(e["input_tokens"] for e in events)
    output_tokens = sum(e["output_tokens"] for e in events)
    cache_read_tokens = sum(e.get("cache_read_input_tokens") or 0 for e in events)
    cache_write_tokens = sum(e.get("cache_creation_input_tokens") or 0 for e in events)
    cost = pricing_config.calculate_cost(
        provider, model, input_tokens=input_tokens, output_tokens=output_tokens,
        cache_read_tokens=cache_read_tokens, cache_write_tokens=cache_write_tokens,
    )
    return {
        "captured": True,
        "provider": provider,
        "model": model,
        "api_calls": len(events),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cache_read_tokens": cache_read_tokens or None,
        "cache_write_tokens": cache_write_tokens or None,
        "cost_available": cost["available"],
        "cost_usd": cost.get("total_usd"),
        "cost_unavailable_reason": cost.get("reason"),
        "pricing_version": cost.get("pricing_version"),
        # Same measurement-quality vocabulary as session_history.py's
        # _COST_DISPLAY_LABELS -- "ACTUAL" here means real, provider-
        # returned tokens run through the versioned pricing table (never a
        # provider-returned dollar figure, which Anthropic's API doesn't
        # expose). A frontend can render "ACTUAL COST — CALCULATED FROM
        # ACTUAL USAGE" for this exact status rather than inventing its
        # own label.
        "cost_status": "ACTUAL" if cost["available"] else "COST_UNAVAILABLE",
    }


def _estimate_error(run: "Run", usage_summary: dict):
    """Compares this run's real captured usage against its own pre-run
    estimate (if one was made), for future estimate-accuracy measurement.
    None whenever there's nothing real to compare (no usage captured, or
    no available estimate was ever produced for this run) — never a
    fabricated comparison."""
    if not usage_summary.get("captured"):
        return None
    assessment_event = next((e for e in run.events if e["type"] == "risk_assessment"), None)
    estimate = assessment_event.get("estimate") if assessment_event else None
    if not estimate or not estimate.get("available"):
        return None
    low, high = estimate["estimated_total_tokens_range"]
    actual_total = usage_summary["input_tokens"] + usage_summary["output_tokens"]
    midpoint = (low + high) / 2
    return {
        "estimated_total_tokens_range": [low, high],
        "actual_total_tokens": actual_total,
        "within_estimated_range": low <= actual_total <= high,
        "pct_error_vs_midpoint": round(100 * (actual_total - midpoint) / midpoint, 1) if midpoint else None,
        "estimate_method_version": estimate.get("method_version"),
    }


def _persist_run_history(run: Run, usage_start_index: int = None, extra: dict = None) -> None:
    """Append one compact, real record of this run to a small local JSONL
    log — the smallest persistence that survives a server restart, so the
    Dashboard/Sessions pages have something to show beyond in-memory
    state. Never touches Customer app files; this is our own product's
    operational log."""
    tool_calls = [e for e in run.events if e["type"] == "tool_call"]
    approval = next((e for e in run.events if e["type"] == "approval_decision"), None)
    apply_result = next((e for e in run.events if e["type"] == "tool_result" and e.get("tool") == "apply_approved_source_change"), None)
    compile_result = next((e for e in run.events if e["type"] == "tool_result" and e.get("tool") == "run_controlled_compile"), None)
    test_result = next((e for e in run.events if e["type"] == "tool_result" and e.get("tool") == "run_controlled_tests"), None)
    error = next((e for e in run.events if e["type"] == "error"), None)

    model_usage = None
    if usage_start_index is not None:
        # Real API-reported usage for exactly the model calls this run made.
        # None for mock runs, which never call the Anthropic API at all.
        # Keeps the original key names Usage/Sessions already read
        # (provider/model/api_calls/input_tokens/output_tokens) and
        # additively includes cache/cost fields — see docs/PROJECT_STATE.json
        # P0 Workbench cost-transparency task for why those were added.
        summary = _build_usage_summary(usage_start_index)
        if summary["captured"]:
            model_usage = {
                "provider": summary["provider"],
                "model": summary["model"],
                "api_calls": summary["api_calls"],
                "input_tokens": summary["input_tokens"],
                "output_tokens": summary["output_tokens"],
                "cache_read_tokens": summary["cache_read_tokens"],
                "cache_write_tokens": summary["cache_write_tokens"],
                "cost_usd": summary["cost_usd"],
                "pricing_version": summary["pricing_version"],
            }

    record = {
        "run_id": run.id,
        "is_mock": run.id.startswith("mock-"),
        "requirement_excerpt": (run.requirement or "")[:200],
        "final_status": run.status,
        "started_ts": run.events[0]["ts"] if run.events else None,
        "ended_ts": run.events[-1]["ts"] if run.events else None,
        "tool_calls_total": len(tool_calls),
        "approval_decision": approval["decision"] if approval else None,
        "apply_succeeded": apply_result["success"] if apply_result else None,
        "compile": {"success": compile_result["success"], "duration_ms": compile_result["duration_ms"]} if compile_result else None,
        "test": {"success": test_result["success"], "duration_ms": test_result["duration_ms"]} if test_result else None,
        "backend_error": error["message"] if error else None,
        "model_usage": model_usage,
    }
    if extra:
        record.update(extra)
    try:
        with RUN_HISTORY_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
    except OSError:
        pass  # dashboard telemetry is best-effort, never fatal to a run


def _make_dispatch_fn(run: Run):
    def dispatch(name, tool_input):
        stage = STAGE_LABELS.get(name)
        if stage:
            run.set_status(stage)
            run.emit("stage", {"stage": stage})
        run.emit("tool_call", {"tool": name, "input_summary": _safe_input_summary(name, tool_input)})

        start = time.monotonic()
        result_text, is_error = execution_tools.dispatch_execution_tool_call(name, tool_input)
        duration_ms = round((time.monotonic() - start) * 1000, 1)

        event_data = {
            "tool": name, "success": not is_error,
            "duration_ms": duration_ms, "result_size": len(result_text),
        }
        if name in VERIFICATION_TOOLS:
            event_data["summary"] = _bounded_summary(result_text)
        run.emit("tool_result", event_data)
        return result_text, is_error
    return dispatch


def _web_approval_prompt_factory(run: Run):
    def prompt(edit) -> bool:
        decision_queue = queue.Queue()
        run.pending_approvals[edit.id] = decision_queue
        run.set_status("WAITING FOR HUMAN APPROVAL")
        run.emit("proposal", {
            "edit_id": edit.id, "path": edit.path, "diff": edit.diff,
            "is_new_file": edit.is_new_file,
        })
        # BLOCKS this run's background thread until a real POST /decide
        # arrives from the browser — the model cannot supply this itself.
        decision = decision_queue.get()
        run.emit("approval_decision", {"edit_id": edit.id, "decision": decision})
        return decision == "approve"
    return prompt


def _run_agent_thread(run: Run) -> None:
    global _CURRENT_RUN_ID
    tracing.bind_run_id(run.id)  # thread-local context: spans below carry run_id
    execution_tools.set_approval_prompt(_web_approval_prompt_factory(run))
    usage_start_index = len(metrics.get_model_usage_events())
    _CURRENT_RUN_ID = run.id
    try:
        run.set_status("PLANNING")
        run.emit("stage", {"stage": "PLANNING"})
        result = run_agent_loop(
            run.requirement, API_KEY,
            tool_schemas=execution_tools.EXECUTION_TOOL_SCHEMAS,
            dispatch_fn=_make_dispatch_fn(run),
            system_prompt_suffix=EXECUTION_SYSTEM_PROMPT_SUFFIX,
        )
        run.result_text = result
        run.set_status("COMPLETED")
        run.emit("stage", {"stage": "COMPLETED"})
        run.emit("final_result", {"text": result})
    except Exception as exc:  # noqa: BLE001 - never crash the server for a run failure
        run.set_status("FAILED")
        run.emit("stage", {"stage": "FAILED"})
        run.emit("error", {"message": str(exc)})
    finally:
        execution_tools.set_approval_prompt(execution_tools._default_approval_prompt)
        _release_run_slot()
        _persist_run_history(run, usage_start_index=usage_start_index)


def _run_mock_thread(run: Run) -> None:
    """DEV/VERIFICATION ONLY — never calls the Anthropic API, never touches
    real source, never calls a real tool. Replays a fixed, clearly-labeled
    event sequence through the exact same Run/SSE plumbing the real agent
    uses, so the frontend fix can be re-verified after a server restart
    without spending real tokens. Durations match this session's actual
    completed real run (compile ~15.3s, tests ~19.0s) for a realistic
    reproduction of the reported bug. Still requires a real human click on
    Approve/Reject — this only fakes the model/tool side, not the approval
    boundary, which is the one thing we must never simulate."""
    try:
        run.set_status("PLANNING")
        run.emit("stage", {"stage": "PLANNING"})
        time.sleep(0.3)

        run.set_status("REPOSITORY INVESTIGATION")
        run.emit("stage", {"stage": "REPOSITORY INVESTIGATION"})
        for tool, arg in [
            ("list_repository_files", "app/src/test/java/com/example/customer"),
            ("list_repository_files", "app/src/main/java/com/example/customer"),
        ]:
            run.emit("tool_call", {"tool": tool, "input_summary": arg})
            time.sleep(0.2)
            run.emit("tool_result", {"tool": tool, "success": True, "duration_ms": 12.0, "result_size": 90})

        run.set_status("PROPOSING CHANGE")
        run.emit("stage", {"stage": "PROPOSING CHANGE"})
        run.emit("tool_call", {"tool": "propose_source_change", "input_summary": "app/src/test/java/com/example/customer/MockDemoTest.java"})

        decision_queue = queue.Queue()
        edit_id = "mockdemo"
        run.pending_approvals[edit_id] = decision_queue
        run.set_status("WAITING FOR HUMAN APPROVAL")
        run.emit("proposal", {
            "edit_id": edit_id,
            "path": "app/src/test/java/com/example/customer/MockDemoTest.java",
            "diff": "--- /dev/null\n+++ b/app/src/test/java/com/example/customer/MockDemoTest.java\n"
                    "@@ -0,0 +1,4 @@\n+package com.example.customer;\n+\n+public class MockDemoTest {\n+}\n",
            "is_new_file": True,
        })
        tracing.bind_run_id(run.id)
        with tracing.span("approval.gate", edit_id=edit_id, mock=True) as _sp:
            decision = decision_queue.get()  # still a REAL blocking wait on a REAL browser click
            _sp.set_attribute("approval.decision", "approved" if decision == "approve" else "rejected")
        run.emit("approval_decision", {"edit_id": edit_id, "decision": decision})

        if decision != "approve":
            run.set_status("COMPLETED")
            run.emit("stage", {"stage": "COMPLETED"})
            run.emit("final_result", {"text": "[MOCK RUN] Proposal was rejected by the human operator. No change applied."})
            return

        run.set_status("APPLYING CHANGE")
        run.emit("stage", {"stage": "APPLYING CHANGE"})
        run.emit("tool_call", {"tool": "apply_approved_source_change", "input_summary": edit_id})
        time.sleep(0.2)
        run.emit("tool_result", {"tool": "apply_approved_source_change", "success": True, "duration_ms": 3.0, "result_size": 60})

        run.set_status("BUILDING")
        run.emit("stage", {"stage": "BUILDING"})
        run.emit("tool_call", {"tool": "run_controlled_compile", "input_summary": ""})
        time.sleep(1.0)  # shortened stand-in for the real ~15.3s wait
        run.emit("tool_result", {
            "tool": "run_controlled_compile", "success": True, "duration_ms": 15327.0,
            "result_size": 340, "summary": "[MOCK] compile SUCCEEDED in 15327.0ms\nBUILD SUCCESS",
        })

        run.set_status("TESTING")
        run.emit("stage", {"stage": "TESTING"})
        run.emit("tool_call", {"tool": "run_controlled_tests", "input_summary": ""})
        time.sleep(1.0)  # shortened stand-in for the real ~19.0s wait
        run.emit("tool_result", {
            "tool": "run_controlled_tests", "success": True, "duration_ms": 18972.0,
            "result_size": 310, "summary": "[MOCK] test SUCCEEDED in 18972.0ms\nBUILD SUCCESS (0 tests run)",
        })

        run.result_text = (
            "[MOCK RUN — no Anthropic API call was made] Proposal approved by the "
            "human operator, applied, compiled successfully, and tests ran "
            "successfully. This text simulates the agent's closing summary."
        )
        run.set_status("COMPLETED")
        run.emit("stage", {"stage": "COMPLETED"})
        run.emit("final_result", {"text": run.result_text})
    except Exception as exc:  # noqa: BLE001
        run.set_status("FAILED")
        run.emit("stage", {"stage": "FAILED"})
        run.emit("error", {"message": f"[MOCK RUN] {exc}"})
    finally:
        _persist_run_history(run)


# --- Trainer demo: deterministic catalogue execution ----------------------
#
# RELIABILITY/CORRECTION PHASE (2026-09-13): this path no longer runs a
# free-form LLM tool-calling agent at all. A public requirement is
# normalized by demo_catalogue.normalize_requirement() — a pure,
# zero-API-cost, deterministic function — into one of exactly 5 supported
# operations before any expensive work happens; anything that doesn't
# normalize is authorization-gated immediately (see assess_trainer_
# requirement/start_trainer_run below), never reaching this thread. Every
# mutation, commit, push, and deploy below runs against a FRESH, isolated
# git clone (agent/demo_execution.py) — the long-lived platform-backend
# server process's own checkout is never touched by public input. This
# is a separate, additive code path — it never replaces or weakens the
# default human-approval flow used by /api/runs.

CUSTOMER_APP_PROJECT_ID = "e19ceaff-846f-4d4a-b840-ce1248dd3325"
RAILWAY_ENVIRONMENT = "production"


def _run_controlled(argv, cwd, timeout_s):
    """Same controlled-subprocess discipline as build_tools.py: explicit
    argv list, shell=False, bounded timeout, output captured not streamed
    raw to the trainer. Resolves argv[0] via shutil.which() first — on
    Windows, CLI tools installed through npm (railway, vercel) are .cmd
    shims, and CreateProcess cannot launch a bare 'railway' without an
    extension; resolving the real path still avoids shell=True entirely.

    encoding="utf-8" is explicit and load-bearing, not a guess: captured
    Railway CLI output was confirmed byte-for-byte to be well-formed
    UTF-8 (its status bullet "●" is U+25CF, encoded as the 3 bytes
    E2 97 8F). Without an explicit encoding, Python's text=True falls
    back to the OS locale's codepage — cp1252 on this machine — which has
    no mapping for byte 0x8F (the last byte of that sequence) and raises
    UnicodeDecodeError inside subprocess.Popen's background reader
    threads. That exception doesn't propagate to this function's return
    value; the practical effect was captured output silently coming back
    empty/truncated, which then failed the "Online" in status_out check
    even on a genuinely successful deploy. errors="replace" is defense
    in depth for any future byte sequence that isn't valid UTF-8 either
    — it substitutes U+FFFD rather than raising, so a real decoding
    anomaly becomes visible in the returned text instead of crashing a
    background thread invisibly again."""
    resolved = shutil.which(argv[0])
    argv = [resolved or argv[0], *argv[1:]]
    try:
        proc = subprocess.run(
            argv, cwd=str(cwd), capture_output=True, text=True,
            encoding="utf-8", errors="replace",
            timeout=timeout_s, shell=False,
        )
        return proc.returncode == 0, (proc.stdout or "") + (proc.stderr or "")
    except subprocess.TimeoutExpired:
        return False, f"timed out after {timeout_s}s"
    except OSError as exc:
        return False, str(exc)


def _fetch_public_app(timeout_s=15):
    try:
        with urllib.request.urlopen(PUBLIC_CUSTOMER_APP_URL, timeout=timeout_s) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, OSError) as exc:
        return None, str(exc)


def _verify_content_with_retry(operation_id, expected_value, deployment_identity_confirmed,
                                max_wait_s=90, poll_interval_s=10):
    """Real gap found live (2026-09-13, this exact task's first real
    production acceptance run): Railway's own deployment record can
    report a build as SUCCESS while the actual traffic-serving container
    has not yet fully replaced the old one — a single immediate content
    check right after deployment-identity confirmation can therefore
    observe stale content and report a false FAILED, even though the
    real deploy is genuinely still completing its cutover. This retries
    the TARGETED content assertion (never a whole-page substring check)
    for a bounded window, but ONLY when deployment identity is already
    confirmed — if identity itself was never confirmed, a single fetch is
    enough (there's no real deployment to wait on)."""
    max_wait_s = max_wait_s if deployment_identity_confirmed else 0
    waited = 0
    while True:
        after_status, after_html = _fetch_public_app()
        live_value = demo_catalogue.extract_current_value(after_html, operation_id) if after_html else None
        if live_value == expected_value or waited >= max_wait_s:
            return after_status, after_html, live_value, live_value == expected_value
        time.sleep(poll_interval_s)
        waited += poll_interval_s


def _check_repository_workspace_ready() -> dict:
    """REPOSITORY_WORKSPACE_READY precondition — verified explicitly
    before any source-mutating trainer run, never assumed from an
    accidental current working directory. Root-caused real incident
    (run trainer-6aedf022, 2026-09-10): `railway up` does not upload
    .git, so a genuinely fresh deploy could reach COMMITTING — after
    real API cost was already spent on investigation/apply/build —
    before discovering there was no usable git repository at all. This
    check must run BEFORE the agent loop starts, not after apply."""
    checks = {
        "repo_root_exists": REPO_ROOT.is_dir(),
        "app_source_tree_exists": (APP_DIR / "src").is_dir(),
    }
    is_repo_ok, is_repo_out = _run_controlled(["git", "rev-parse", "--is-inside-work-tree"], REPO_ROOT, 10)
    checks["git_repository_usable"] = is_repo_ok and is_repo_out.strip() == "true"
    head_ok, head_out = _run_controlled(["git", "rev-parse", "--short", "HEAD"], REPO_ROOT, 10)
    checks["head_resolvable"] = head_ok and bool(head_out.strip())
    return {"ready": all(checks.values()), "checks": checks}


def _tests_applicable() -> bool:
    """Real, checkable fact — not a guess: does app/src/test/java contain
    any .java file at all right now?"""
    test_dir = APP_DIR / "src" / "test" / "java"
    return test_dir.is_dir() and any(test_dir.rglob("*.java"))


# Real incident (trainer-7769757e/trainer-4733d1c0 lineage): "no test
# files exist" was being labeled TESTING — NOT APPLICABLE unconditionally.
# That is only honestly true for a change with NO Java test surface at
# all (a static resource) — for a Java source change, the correct label
# is NOT CONFIGURED ("testing should reasonably apply, but this project
# has no automated coverage for it yet"), a real, distinct, and more
# actionable truth. NO TEST FILES != TESTING NOT APPLICABLE.
_TESTING_STATES_ALLOWING_COMMIT = frozenset({"PASSED", "NOT_APPLICABLE", "NOT_CONFIGURED"})


def _determine_testing_state(changed_path, test_events: list) -> dict:
    """Returns {'state', 'reason'} — one real, checkable fact, never a
    default/guess. `state` is one of PASSED/FAILED/NOT_APPLICABLE/
    NOT_CONFIGURED/SKIPPED. Commit is permitted only when `state` is in
    _TESTING_STATES_ALLOWING_COMMIT — SKIPPED (real applicable tests
    existed but were not run) blocks exactly like FAILED, because unlike
    NOT_CONFIGURED it is not a project-level gap, it is this run's own
    omission."""
    if test_events:
        passed = all(e.get("success") for e in test_events)
        return {
            "state": "PASSED" if passed else "FAILED",
            "reason": f"run_controlled_tests was actually invoked ({len(test_events)} result(s))",
        }
    # Real recruiter-facing defect (JOB-SEARCH P0, 2026-09-12): this check
    # must be decided from the CHANGED FILE's own test surface, never from
    # "does the project have ANY test file anywhere." The previous version
    # checked has_any_test_file before is_static_resource, so a genuine
    # static-only UI change (e.g. a heading/footer text edit) was labeled
    # SKIPPED — and therefore BLOCKED commit — the moment the Customer app
    # had ANY Java test file at all, even though that static resource can
    # never have Java tests targeting it. Static resources are decided
    # first and unconditionally: Maven's test phase has no mechanism to
    # exercise HTML/JS content regardless of what else exists in the repo.
    is_static_resource = bool(changed_path) and changed_path.startswith("app/src/main/resources/static/")
    if is_static_resource:
        return {
            "state": "NOT_APPLICABLE",
            "reason": f"{changed_path} is a static resource; Maven's test phase has no mechanism to exercise HTML/JS content directly (see production-verify's HTTP content check for this class of change instead)",
        }
    has_any_test_file = _tests_applicable()
    if has_any_test_file:
        return {
            "state": "SKIPPED",
            "reason": "app/src/test/java has real test file(s), but none were run for this Java source change",
        }
    return {
        "state": "NOT_CONFIGURED",
        "reason": "app/src/test/java has no test files yet — testing would reasonably apply to a Java source change, but no automated coverage exists in this project yet",
    }


def _run_trainer_thread(run: "Run", requirement: str, normalized: "demo_catalogue.NormalizedRequest") -> None:
    # NOTE: the run slot is reserved synchronously by start_trainer_run()
    # BEFORE this thread is even started (see _reserve_run_slot) — this
    # thread only ever runs once that reservation, AND demo_catalogue
    # normalization, already succeeded. Zero API/agent calls happen in
    # this function — the entire mutation is deterministic.
    run.trainer_changed_path = normalized.target_file
    workspace = None
    try:
        run.set_status("APPLYING CHANGE")
        run.emit("stage", {"stage": "APPLYING CHANGE"})
        workspace, clone_ok, clone_out = demo_execution.create_isolated_workspace(run.id)
        run.emit("workspace", {"isolated": True, "ok": clone_ok})
        if not clone_ok:
            run.emit("error", {"message": f"Could not create an isolated workspace (git clone failed) — not modifying anything: {clone_out[-400:]}"})
            run.set_status("FAILED")
            run.emit("stage", {"stage": "FAILED"})
            return

        target_path = workspace / normalized.target_file
        try:
            old_content = target_path.read_text(encoding="utf-8")
        except OSError as exc:
            run.emit("error", {"message": f"Could not read {normalized.target_file} in the isolated workspace: {exc}"})
            run.set_status("FAILED")
            run.emit("stage", {"stage": "FAILED"})
            return

        # WORKBENCH TRUTHFULNESS FIX (2026-09-13, found live via this
        # session's own adversarial re-run of the DOSS-care requirement
        # in reverse): this decision must be made from LIVE PRODUCTION,
        # never from the isolated workspace's freshly-cloned-from-GitHub
        # source. Real defect this closes: each run clones a FRESH
        # workspace from GitHub (see demo_execution.create_isolated_
        # workspace), but Railway is deployed straight from that
        # disposable clone's own files, never from a GitHub push (which
        # only happens if DEMO_GIT_PUSH_TOKEN is configured — currently
        # NOT_CONFIGURED, ACT-007). So GitHub source and live production
        # can genuinely diverge the moment any run changes production
        # without a successful push — a later run comparing against the
        # GitHub-derived clone (as this code previously did) can falsely
        # declare NO_CHANGE_NEEDED while production still shows the OLD
        # value, since it never actually checked production at all. The
        # isolated workspace's `old_content` remains correct and
        # necessary for constructing the diff below — the anchor pattern
        # matches structurally regardless of which value it currently
        # holds — only the no-op SHORT-CIRCUIT must be decided from what
        # is actually live.
        prod_status_precheck, prod_html_precheck = _fetch_public_app()
        live_current_value = (
            demo_catalogue.extract_current_value(prod_html_precheck, normalized.operation_id)
            if prod_html_precheck else None
        )
        if live_current_value == normalized.new_value:
            run.set_status("NO_CHANGE_NEEDED")
            run.emit("no_change_needed", {
                "reason": f"{normalized.human_name} already has the requested value in live production — no source was modified, nothing was deployed.",
            })
            run.emit("stage", {"stage": "NO_CHANGE_NEEDED"})
            run.emit("final_result", {"text": f"No change needed: {normalized.human_name} is already \"{normalized.new_value}\" in production."})
            return

        # A second real gap this same precheck exposes: GitHub's own
        # tracked source (mirrored into this fresh isolated-workspace
        # clone) can ALREADY equal the requested value even while live
        # production is stale — exactly the case above, just from the
        # other side. demo_catalogue.apply_operation() correctly refuses
        # to fabricate a no-op diff (old line == new line) when asked to,
        # so that path must never be attempted here; instead, redeploy
        # this already-correct isolated workspace as-is (mirrors the
        # Reset flow's existing "nothing to commit is expected, deploy
        # must still run" tolerance — see docs/LESSONS.md).
        source_already_correct = demo_catalogue.extract_current_value(old_content, normalized.operation_id) == normalized.new_value
        if source_already_correct:
            run.emit("stage", {
                "stage": "TESTING — NOT APPLICABLE",
                "reason": f"{normalized.target_file} already has the requested value in this run's own source; nothing to commit — redeploying as-is to correct stale production.",
            })
        else:
            try:
                new_content = demo_catalogue.apply_operation(old_content, normalized.operation_id, normalized.new_value)
                line_idx, old_line, new_line = demo_catalogue.compute_single_line_diff(old_content, new_content)
            except RuntimeError as exc:
                run.emit("error", {"message": f"Deterministic mutation refused (fail-closed, not applied): {exc}"})
                run.set_status("FAILED")
                run.emit("stage", {"stage": "FAILED"})
                return
            target_path.write_text(new_content, encoding="utf-8")
            run.emit("diff", {"file": normalized.target_file, "line_changed": line_idx, "old_line": old_line, "new_line": new_line})

            # TESTING — deterministic, never guessed: a single-field
            # static HTML text substitution genuinely has no Java test
            # surface.
            run.emit("stage", {
                "stage": "TESTING — NOT APPLICABLE",
                "reason": f"{normalized.target_file} is a static resource changed by a deterministic single-line substitution; Maven's test phase has no mechanism to exercise it (see the targeted production assertion below instead)",
            })

        # COMMIT — isolated workspace, dedicated demo/<run_id> branch,
        # never master directly.
        run.set_status("COMMITTING")
        run.emit("stage", {"stage": "COMMITTING"})
        commit_msg = f"Demo: {normalized.human_name} -> {normalized.new_value!r}"[:100]
        branch, commit_ok, commit_out = demo_execution.commit_change(workspace, run.id, normalized.target_file, commit_msg)
        # "nothing to commit" is expected and NOT fatal when the source
        # was already correct (see source_already_correct above) — same
        # tolerance the Reset flow already relies on (docs/LESSONS.md).
        if not commit_ok and not (source_already_correct and "nothing to commit" in commit_out.lower()):
            run.emit("error", {"message": f"Git commit failed, deployment aborted: {commit_out[-400:]}"})
            run.set_status("FAILED")
            run.emit("stage", {"stage": "FAILED"})
            return
        # Layer 3 evidence, enforced not just tested: confirm the commit
        # touched ONLY the one expected file before ever deploying it —
        # meaningless (and skipped) when nothing was actually committed.
        if commit_ok:
            changed_files = demo_execution.get_changed_files(workspace)
            if changed_files != [normalized.target_file]:
                run.emit("error", {"message": f"Commit touched unexpected files {changed_files} (expected only {[normalized.target_file]}) — blocking, not deployed."})
                run.set_status("FAILED")
                run.emit("stage", {"stage": "FAILED"})
                return
        production_commit = demo_execution.get_commit_sha(workspace)
        run.emit("commit", {"sha": production_commit, "path": normalized.target_file, "branch": branch})

        # PUSH — never fatal to the deploy itself (see ACT-007/demo_execution.py).
        # NOT_CONFIGURED is an honest, expected precondition (no
        # DEMO_GIT_PUSH_TOKEN provisioned — an explicit, still-open Owner
        # decision, see ACT-007) and must never be reported as an "error"
        # event: only a genuine attempted-and-failed push (FAILED) is.
        # Real incident this fixes: the Owner's "Built with DOSS care" run
        # (trainer-25c4e8bb, 2026-09-13) genuinely COMPLETED — real commit,
        # real deploy, real production verification — but the UI showed an
        # alarming "ERROR: git push failed..." line for this exact ordinary
        # not-configured case, indistinguishable from a real failure.
        run.set_status("PUSHING")
        run.emit("stage", {"stage": "PUSHING"})
        push_status, push_out = demo_execution.push_change(workspace, branch)
        run.emit("push", {
            "status": push_status,
            "output": None if push_status == demo_execution.PUSH_STATUS_PUSHED else push_out[-400:],
        })
        if push_status == demo_execution.PUSH_STATUS_FAILED:
            run.emit("error", {"message": f"git push failed (deploy continues from the isolated workspace regardless): {push_out[-400:]}"})

        # DEPLOY — from the ISOLATED workspace's own app/ directory, never
        # the long-lived server's own APP_DIR. Capture a real reference
        # TIMESTAMP immediately before triggering, per Layer 7 — see
        # demo_execution.wait_for_new_deployment's docstring for the real
        # bug (three live acceptance runs) this replaced an ID-diff
        # check with: a stale, unrelated OLD deployment could otherwise
        # be mistaken for "the new one" simply because its id differed.
        run.set_status("DEPLOYING")
        run.emit("stage", {"stage": "DEPLOYING"})
        deploy_triggered_after = demo_execution.server_verified_now_iso(PUBLIC_CUSTOMER_APP_URL)
        deploy_ok, deploy_out = demo_execution.trigger_deploy(
            workspace / "app", CUSTOMER_APP_PROJECT_ID, RAILWAY_SERVICE_NAME, RAILWAY_ENVIRONMENT)
        if not deploy_ok:
            run.emit("error", {"message": f"Railway deploy trigger failed: {deploy_out[-400:]}"})
            run.set_status("FAILED")
            run.emit("stage", {"stage": "FAILED"})
            return

        # VERIFY — BOTH real deployment identity (Railway's own records,
        # never HTTP 200/CLI text/elapsed time) AND a targeted production
        # assertion (the exact field's live value, never a whole-file
        # substring containment check).
        run.set_status("VERIFYING PRODUCTION")
        run.emit("stage", {"stage": "VERIFYING PRODUCTION"})
        new_deployment_id, deploy_status, waited_s = demo_execution.wait_for_new_deployment(
            CUSTOMER_APP_PROJECT_ID, RAILWAY_SERVICE_NAME, RAILWAY_ENVIRONMENT, deploy_triggered_after, workspace)
        deployment_identity_confirmed = new_deployment_id is not None and deploy_status.upper() == "SUCCESS"

        after_status, after_html, live_value, content_verified = _verify_content_with_retry(
            normalized.operation_id, normalized.new_value, deployment_identity_confirmed)

        run.emit("deployment", {
            "production_commit": production_commit,
            "public_url": PUBLIC_CUSTOMER_APP_URL,
            "http_status": after_status,
            "deploy_triggered_after": deploy_triggered_after,
            "new_deployment_id": new_deployment_id,
            "deployment_status": deploy_status,
            "deployment_identity_confirmed": deployment_identity_confirmed,
            "content_verified": content_verified,
            "live_value": live_value,
            "verified": deployment_identity_confirmed and content_verified,
            "waited_seconds": waited_s,
        })

        deploy_failed_explicitly = any(marker in deploy_status.upper() for marker in ("FAIL", "CRASH"))
        if deployment_identity_confirmed and content_verified:
            run.set_status("COMPLETED")
            run.emit("stage", {"stage": "COMPLETED"})
            run.emit("final_result", {"text": f"{normalized.human_name} is now \"{normalized.new_value}\" in production (deployment {new_deployment_id}, commit {production_commit})."})
        elif deploy_failed_explicitly:
            run.emit("error", {"message": f"Railway reported a failed deployment (status={deploy_status})."})
            run.set_status("FAILED")
            run.emit("stage", {"stage": "FAILED"})
        elif deployment_identity_confirmed and not content_verified:
            # A CONFIRMED negative result, not an ambiguous one: the new
            # deployment genuinely is serving, but the requested field's
            # live value does not match what was requested.
            run.emit("error", {"message": f"New deployment {new_deployment_id} is live, but {normalized.human_name} shows {live_value!r}, not the requested {normalized.new_value!r} — confirmed failure."})
            run.set_status("FAILED")
            run.emit("stage", {"stage": "FAILED"})
        else:
            run.emit("error", {"message": f"Deployment identity could not be confirmed within the wait window (status={deploy_status}). This is NOT a confirmed failure — check manually."})
            run.set_status("DEPLOYMENT_STATUS_UNKNOWN")
            run.emit("stage", {"stage": "DEPLOYMENT_STATUS_UNKNOWN"})
    except Exception as exc:  # noqa: BLE001
        run.emit("error", {"message": str(exc)})
        run.set_status("FAILED")
        run.emit("stage", {"stage": "FAILED"})
    finally:
        if workspace is not None:
            demo_execution.cleanup_workspace(workspace)
        _release_run_slot()
        global _LAST_TRAINER_RUN_FINISHED_AT
        _LAST_TRAINER_RUN_FINISHED_AT = time.monotonic()
        # Honestly ACTUAL USAGE NOT CAPTURED — this path makes zero API
        # calls by design (see the module header comment above), never
        # estimated, never fabricated as if a model call happened.
        usage_summary = _build_usage_summary(run.trainer_usage_start_index)
        usage_summary["elapsed_seconds"] = round(run.events[-1]["ts"] - run.events[0]["ts"], 1) if run.events else None
        usage_summary["tool_call_count"] = 0
        run.emit("usage_summary", usage_summary)
        commit_event = next((e for e in run.events if e["type"] == "commit"), None)
        deploy_event = next((e for e in run.events if e["type"] == "deployment"), None)
        _persist_run_history(run, usage_start_index=run.trainer_usage_start_index, extra={
            "session_type": "trainer_demo",
            "requirement": requirement,
            "normalized_request": dataclasses.asdict(normalized),
            "production_commit": commit_event["sha"] if commit_event else None,
            "deployment": deploy_event if deploy_event else None,
        })


# --- HTTP routes ---------------------------------------------------------

@owner_auth.require_owner
async def start_run(request: Request):
    body = await request.json()
    requirement = (body.get("requirement") or "").strip()
    if not requirement:
        return JSONResponse({"error": "requirement is required"}, status_code=400)

    run_id = uuid.uuid4().hex[:8]
    if not _reserve_run_slot(run_id):
        return JSONResponse({
            "busy": True,
            "message": "Another run is currently in progress. Try again shortly.",
        }, status_code=409)
    run = Run(run_id, requirement)
    RUNS[run_id] = run

    thread = threading.Thread(target=_run_agent_thread, args=(run,), daemon=True)
    thread.start()
    return JSONResponse({"run_id": run_id})


@owner_auth.require_owner
async def start_mock_run(request: Request):
    """DEV/VERIFICATION ONLY: re-exercise the SSE/UI plumbing (including a
    real human approval click) without any Anthropic API call. See
    _run_mock_thread's docstring."""
    run_id = "mock-" + uuid.uuid4().hex[:8]
    run = Run(run_id, "[MOCK RUN] UI verification — no real agent call")
    RUNS[run_id] = run
    thread = threading.Thread(target=_run_mock_thread, args=(run,), daemon=True)
    thread.start()
    return JSONResponse({"run_id": run_id})


_AUTHORIZATION_REQUIRED_MESSAGE = (
    "Authorization required. This request is outside the autonomous "
    "public-demo scope and would require owner approval because of its "
    "size or impact. Without approval, you can try one of these verified "
    "demo changes:"
)


def _assess_public_demo_requirement(requirement: str) -> dict:
    """The single deterministic, zero-API-cost authority for the public
    demo path — used identically by assess_trainer_requirement (a UI
    preview call) and start_trainer_run (the actual gate), so the two can
    never silently diverge. Rejects as early and cheaply as possible:
    length cap -> demo_catalogue normalization -> risk_policy keyword
    denylist on the raw text (defense in depth) — all pure Python, no
    model call, before any decision to execute."""
    if len(requirement) > TRAINER_REQUIREMENT_MAX_CHARS:
        return {
            "decision": "blocked",
            "message": _AUTHORIZATION_REQUIRED_MESSAGE,
            "reason": f"Requirement exceeds the demo's {TRAINER_REQUIREMENT_MAX_CHARS}-character limit.",
            "suggested_examples": demo_catalogue.SUGGESTED_EXAMPLES,
        }
    try:
        normalized = demo_catalogue.normalize_requirement(requirement)
    except (demo_catalogue.UnsupportedRequirement, demo_catalogue.InvalidValue) as exc:
        return {
            "decision": "blocked",
            "message": _AUTHORIZATION_REQUIRED_MESSAGE,
            "reason": str(exc),
            "suggested_examples": demo_catalogue.SUGGESTED_EXAMPLES,
        }

    # Defense in depth: even a successfully-normalized request's raw text
    # is still checked against the existing keyword denylist (catches,
    # e.g., a supported field's new value smuggling a dangerous phrase).
    keyword_check = risk_policy.classify(requirement)
    if keyword_check["decision"] != "auto":
        return {
            "decision": "blocked",
            "message": _AUTHORIZATION_REQUIRED_MESSAGE,
            "reason": keyword_check["reason"],
            "suggested_examples": demo_catalogue.SUGGESTED_EXAMPLES,
        }

    return {
        "decision": "auto",
        "operation_id": normalized.operation_id,
        "human_name": normalized.human_name,
        "new_value": normalized.new_value,
        "risk_class": normalized.risk_class,
        "expected_changed_files": list(normalized.expected_changed_files),
        "expected_verification_method": normalized.expected_verification_method,
        "expected_production_assertion": normalized.expected_production_assertion,
        "estimated_cost_usd": 0.0,
        "estimated_cost_note": "This request maps to a deterministic, zero-API-call operation — no model call is made, so the real cost is exactly $0.00, not an estimate.",
        "_normalized": normalized,  # internal use only — stripped before any HTTP response
    }


_PERSON_APPROVES_MESSAGE = (
    "A person approves every change before anything is changed. This request "
    "is within scope and has been checked; it runs once the owner approves it."
)


def _require_person_approval(assessment: dict, headers) -> dict:
    """Owner decision, 2026-10-21: nothing in the Customer App changes until a
    person has approved it. An in-scope request that arrives without the
    owner's approval (owner_auth: OWNER_API_TOKEN, fail-closed) is reported as
    waiting for approval and never starts a run. Before this, an in-scope
    catalogue request was implemented, committed and deployed with no human
    step at all."""
    if assessment.get("decision") != "auto" or owner_auth.is_owner(headers):
        return assessment
    waiting = {k: v for k, v in assessment.items() if k != "_normalized"}
    waiting.update(decision="approval_required", message=_PERSON_APPROVES_MESSAGE,
                   reason="Waiting for the owner's approval.")
    return waiting


async def assess_trainer_requirement(request: Request):
    """Cheap, synchronous, zero-API-cost — lets the trainer UI preview the
    authorization decision before submitting. Never starts any work."""
    body = await request.json()
    requirement = (body.get("requirement") or "").strip()
    assessment = _require_person_approval(
        _assess_public_demo_requirement(requirement), request.headers)
    assessment.pop("_normalized", None)
    return JSONResponse(assessment)


async def get_demo_catalogue(request: Request):
    """Exposes the exact 5 supported example requirements so the frontend
    never hardcodes a second copy that could drift from the real
    deterministic contract."""
    return JSONResponse({"examples": demo_catalogue.SUGGESTED_EXAMPLES})


async def start_trainer_run(request: Request):
    body = await request.json()
    requirement = (body.get("requirement") or "").strip()
    if not requirement:
        return JSONResponse({"error": "requirement is required"}, status_code=400)

    # Cooldown: a short mandatory gap after the previous trainer run
    # finished, before another may start — cheap abuse/cost protection
    # distinct from the one-at-a-time lock below (which only prevents
    # true overlap, not rapid-fire sequential submissions).
    cooldown_remaining = TRAINER_COOLDOWN_SECONDS - (time.monotonic() - _LAST_TRAINER_RUN_FINISHED_AT)
    if cooldown_remaining > 0:
        return JSONResponse({
            "busy": True,
            "message": f"A demo deployment just finished. Please wait {int(cooldown_remaining) + 1}s before trying again.",
            "cooldown_seconds": int(cooldown_remaining) + 1,
        }, status_code=429)

    # Re-derive server-side — never trust a client-displayed assessment
    # as the actual authorization decision. Rejects before any thread/
    # workspace/deploy cost is spent.
    assessment = _require_person_approval(
        _assess_public_demo_requirement(requirement), request.headers)
    if assessment["decision"] != "auto":
        assessment.pop("_normalized", None)
        return JSONResponse({"blocked": True, "assessment": assessment})
    normalized = assessment.pop("_normalized")

    run_id = "trainer-" + uuid.uuid4().hex[:8]
    # Reserve the single global run slot SYNCHRONOUSLY, before the
    # background thread starts — a real production Git/Railway pipeline
    # runs behind this, so two overlapping public submissions could
    # otherwise race on the same isolated workspace/deployment.
    if not _reserve_run_slot(run_id):
        return JSONResponse({
            "busy": True,
            "message": "A demo deployment is currently running. Try again shortly.",
        }, status_code=409)
    run = Run(run_id, requirement)
    run.trainer_usage_start_index = len(metrics.get_model_usage_events())
    RUNS[run_id] = run
    run.emit("risk_assessment", assessment)

    thread = threading.Thread(target=_run_trainer_thread, args=(run, requirement, normalized), daemon=True)
    thread.start()
    return JSONResponse({"blocked": False, "run_id": run_id, "assessment": assessment})


async def get_target_app(request: Request):
    return JSONResponse(TARGET_APPLICATION)


async def get_verified_workbench_run(request: Request):
    """RECRUITER-FACING VERIFIED-RUN P0 (2026-09-13): the single source
    of truth for the Workbench's 'SEE A VERIFIED RUN' CTA. Previously
    that link's destination was a literal hard-coded run_id baked into
    workbench.html — this endpoint replaces it with a real, deterministic
    query (session_history.get_latest_verified_workbench_run_id())
    re-evaluated on every request, so a new qualifying run is picked up
    automatically with no code change. Runs the (potentially slow) real
    DB query in a thread so it can never block the event loop for other
    requests (see the RELIABILITY P0 incident this exact class of bug
    caused for other handlers)."""
    try:
        run_id = await run_in_threadpool(session_history.get_latest_verified_workbench_run_id)
    except Exception as exc:  # noqa: BLE001 - reported, never hidden
        # Ledger unreachable (e.g. no EVENT_LEDGER_DATABASE_URL on a fresh CI
        # runner). Used to surface as a bare HTTP 500 that the page could not
        # parse; now a JSON 503 that says what failed, distinct from the
        # "no verified run yet" 200 below.
        return JSONResponse({"available": False, "run_id": None,
                             "error": f"event ledger unreachable ({type(exc).__name__})"},
                            status_code=503)
    if run_id is None:
        return JSONResponse({"available": False, "run_id": None})
    return JSONResponse({"available": True, "run_id": run_id})


# --- Demo lifecycle: explicit Reset Demo -----------------------------------
#
# JOB-SEARCH P0 (2026-09-12): the public trainer demo can mutate the real
# Customer App's static homepage. Multiple recruiters may use it, so a
# safe lifecycle is required — this project chose the "explicit Reset
# Demo" approach (not a background TTL scheduler, which would need to
# survive process restarts to be trustworthy, and not a silent reset,
# which could discard a recruiter's own result before they've seen it).
#
# REAL FINDING from the first live production demo run this task performed
# (trainer-7e098fb3, 2026-09-12): an earlier design read the baseline from
# a git tag (`demo-baseline`) via `git show <tag>:<path>`. That works on
# any real developer checkout, but the DEPLOYED platform-backend container
# has no such tag — its Dockerfile deliberately `git init`s a fresh,
# disconnected local repo with no history/remote at all when none is
# uploaded (see the Dockerfile's own documented ROOT CAUSE comment; this
# predates today's push/reset requirements). Reset therefore uses a plain
# file snapshot (agent/demo_baseline/) instead — it ships with the image
# via `COPY . .` regardless of git history, so it works identically in
# local dev and in the real deployed container. Commit/push/deploy still
# run for real; only the SOURCE of the baseline content stopped depending
# on git history.
DEMO_BASELINE_FILE = Path(__file__).resolve().parent / "demo_baseline" / "index.html"
DEMO_RESETTABLE_PATH = "app/src/main/resources/static/index.html"

_reset_state = {"status": "idle", "message": None}


def _read_demo_baseline():
    try:
        return DEMO_BASELINE_FILE.read_text(encoding="utf-8")
    except OSError:
        return None


def _run_reset_thread():
    """RELIABILITY/CORRECTION PHASE (2026-09-13): reset now uses the SAME
    isolated-workspace + deployment-identity discipline as the main
    trainer flow (agent/demo_execution.py) — it must be treated as a real
    software-delivery operation requiring evidence, not merely a command
    that was issued. 'Successful' means canonical state is independently
    confirmed serving in production, via real Railway deployment records,
    never just that a command exited 0."""
    global _reset_state
    workspace = None
    try:
        _reset_state = {"status": "running", "message": "Resetting demo to canonical baseline…"}
        baseline_content = _read_demo_baseline()
        if baseline_content is None:
            _reset_state = {"status": "failed", "message": f"Could not read baseline snapshot file {DEMO_BASELINE_FILE}."}
            return

        # The go/no-go check must ask the REAL deployed Customer App, not
        # any local file — see docs/LESSONS.md's "a deployed container's
        # own local state is not authoritative" entry, the real bug this
        # exact check fixes.
        current_status, current_html = _fetch_public_app()
        if current_status == 200 and current_html == baseline_content:
            _reset_state = {"status": "completed", "message": "Already at canonical baseline — verified live, nothing to reset."}
            return

        workspace, clone_ok, clone_out = demo_execution.create_isolated_workspace("reset")
        if not clone_ok:
            _reset_state = {"status": "failed", "message": f"Could not create isolated workspace: {clone_out[-300:]}"}
            return

        live_path = workspace / DEMO_RESETTABLE_PATH
        try:
            live_path.write_text(baseline_content, encoding="utf-8")
        except OSError as exc:
            _reset_state = {"status": "failed", "message": f"Could not write {DEMO_RESETTABLE_PATH}: {exc}"}
            return

        run_id = f"reset-{uuid.uuid4().hex[:8]}"
        branch, commit_ok, commit_out = demo_execution.commit_change(
            workspace, run_id, DEMO_RESETTABLE_PATH, "Demo: reset to canonical baseline")
        # "nothing to commit" is expected and NOT fatal here: the isolated
        # clone's own file may already match baseline (a fresh clone of
        # a repo already reset by an earlier attempt) even while the real
        # Customer App is still stale — deployment must still proceed.
        if not commit_ok and "nothing to commit" not in commit_out.lower():
            _reset_state = {"status": "failed", "message": f"git commit failed: {commit_out[-300:]}"}
            return

        push_status, push_out = demo_execution.push_change(workspace, branch)
        if push_status == demo_execution.PUSH_STATUS_NOT_CONFIGURED:
            _reset_state = {"status": "running", "message": "Committed; GitHub Push NOT_CONFIGURED (DEMO_GIT_PUSH_TOKEN not set — deploy continues from the isolated workspace regardless)."}
        elif push_status == demo_execution.PUSH_STATUS_FAILED:
            _reset_state = {"status": "running", "message": f"Committed; git push FAILED (deploy continues from the isolated workspace): {push_out[-200:]}"}

        deploy_triggered_after = demo_execution.server_verified_now_iso(PUBLIC_CUSTOMER_APP_URL)
        deploy_ok, deploy_out = demo_execution.trigger_deploy(
            workspace / "app", CUSTOMER_APP_PROJECT_ID, RAILWAY_SERVICE_NAME, RAILWAY_ENVIRONMENT)
        if not deploy_ok:
            _reset_state = {"status": "failed", "message": f"Railway deploy failed: {deploy_out[-300:]}"}
            return

        new_deployment_id, deploy_status, waited_s = demo_execution.wait_for_new_deployment(
            CUSTOMER_APP_PROJECT_ID, RAILWAY_SERVICE_NAME, RAILWAY_ENVIRONMENT, deploy_triggered_after, workspace,
            max_wait_s=10 * 60)
        deployment_identity_confirmed = new_deployment_id is not None and deploy_status.upper() == "SUCCESS"

        # Same real gap fixed for the main trainer flow (see
        # _verify_content_with_retry's docstring): a SUCCESS deployment
        # record does not guarantee the traffic-serving container has
        # finished its cutover yet — retry the content check briefly
        # rather than trusting one immediate fetch.
        content_verified = False
        content_wait_s, content_max_wait_s = 0, (90 if deployment_identity_confirmed else 0)
        while True:
            after_status, after_html = _fetch_public_app()
            content_verified = after_status == 200 and after_html == baseline_content
            if content_verified or content_wait_s >= content_max_wait_s:
                break
            time.sleep(10)
            content_wait_s += 10

        if deployment_identity_confirmed and content_verified:
            _reset_state = {"status": "completed", "message": f"Demo reset to canonical baseline — verified live in production (deployment {new_deployment_id})."}
        elif any(marker in deploy_status.upper() for marker in ("FAIL", "CRASH")):
            _reset_state = {"status": "failed", "message": f"Railway reported a failed reset deployment (status={deploy_status})."}
        elif deployment_identity_confirmed and not content_verified:
            _reset_state = {"status": "failed", "message": f"New deployment {new_deployment_id} is live, but production content does not match the canonical baseline — confirmed failure."}
        else:
            _reset_state = {"status": "unknown", "message": f"Reset deployment identity could not be confirmed within the wait window (status={deploy_status}) — check manually."}
    except Exception as exc:  # noqa: BLE001
        _reset_state = {"status": "failed", "message": str(exc)}
    finally:
        if workspace is not None:
            demo_execution.cleanup_workspace(workspace)
        _release_run_slot()


@owner_auth.require_owner
async def start_demo_reset(request: Request):
    # A reset redeploys the Customer App, so it is a change like any other:
    # owner-approved only (2026-10-21).
    if not _reserve_run_slot("demo-reset"):
        return JSONResponse({
            "busy": True,
            "message": "A demo run or reset is already in progress. Try again shortly.",
        }, status_code=409)
    thread = threading.Thread(target=_run_reset_thread, daemon=True)
    thread.start()
    return JSONResponse({"started": True})


async def get_demo_reset_status(request: Request):
    return JSONResponse(_reset_state)


async def home_page(request: Request):
    """Sprint 14: the recruiter-facing home page at "/".

    Until this sprint "/" served the Workbench. That was the right default
    while the only audience was the Owner, and the wrong one the moment the
    URL started arriving on a CV: a recruiter opening the root landed on an
    internal delivery console that never says whose work it is. The Workbench
    is unchanged and still lives at /workbench -- it is a good destination and
    a poor front door."""
    return FileResponse(str(WEB_DIR / "home.html"))


async def private_surface_not_found(request: Request):
    """A private surface's raw filename must not fall through to the static
    mount. Registered ahead of Mount("/") only when private surfaces are
    disabled; see PRIVATE_SURFACES_ENABLED."""
    return PlainTextResponse("404 Not Found", status_code=404)


async def case_study_durable_agent_page(request: Request):
    """Sprint 14: the durable-agent crash-recovery case study, linked from the
    home page's second proof card. Static; every claim on it was revalidated
    against agent/durable_workflow.py, agent/workflow_drill.py and the
    recorded production restart before publication."""
    return FileResponse(str(WEB_DIR / "case-study-durable-agent.html"))


async def workbench_page(request: Request):
    return FileResponse(str(WEB_DIR / "workbench.html"))


async def control_plane_page(request: Request):
    """Internal/debug human-approval tool — not linked from public
    navigation (see docs/DECISIONS.md), but deliberately not deleted.

    Automation Sprint 4: owner-only. Served to a request carrying the owner
    token, or locally when PRIVATE_SURFACES_ENABLED is set (the existing
    switch for internal tools). Everyone else gets the same 404 as any
    unknown path, so production does not advertise it. The APIs it drives
    (/api/runs, /decide) check the owner token themselves either way."""
    if not (PRIVATE_SURFACES_ENABLED or owner_auth.is_owner(request.headers)):
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return FileResponse(str(WEB_DIR / "control-plane.html"))


async def redirect_trainer_to_workbench(request: Request):
    return RedirectResponse(url="/workbench", status_code=308)


async def redirect_sessions_to_usage(request: Request):
    return RedirectResponse(url="/usage", status_code=308)


async def learn_page(request: Request):
    """Serves the Learn SPA shell for the landing page AND every nested
    recursive topic route (/learn/system-design/databases/...). The path
    is validated against the real canonical tree here, server-side, so an
    unknown slug path genuinely returns HTTP 404 rather than a client-side
    illusion of one — the client-side router (learn.js) then renders the
    resolved node from the same tree data, never re-deciding validity."""
    raw_path = request.path_params.get("path", "")
    segments = [s for s in raw_path.split("/") if s]
    if segments:
        node, _breadcrumb = learn_tree.resolve_path(segments)
        if node is None:
            return PlainTextResponse(
                f"404 — no Learn topic found at /learn/{raw_path}", status_code=404,
            )
    return FileResponse(str(WEB_DIR / "learn.html"))


async def get_learn_tree_data(request: Request):
    return JSONResponse(learn_tree.load_tree())


async def get_ai_intelligence_dates(request: Request):
    """Real committed dates only -- an empty list is a truthful "nothing
    published yet", not an error, since the daily routine may not have
    run/pushed its first public file yet."""
    return JSONResponse({"dates": ai_intelligence.list_dates()})


async def get_ai_intelligence_day(request: Request):
    date = request.path_params.get("date", "")
    markdown = ai_intelligence.read_day(date)
    if markdown is None:
        return JSONResponse({"error": f"No public AI-intelligence report for {date!r}"}, status_code=404)
    return JSONResponse({"date": date, "sections": ai_intelligence.parse_sections(markdown)})


async def get_learn_book_pdf(request: Request):
    try:
        pdf_bytes, generated_at, is_fresh = learn_pdf.get_or_generate_pdf()
    except Exception as exc:  # noqa: BLE001 - never crash the endpoint; report truthfully instead
        return JSONResponse({"error": f"PDF generation failed: {exc}"}, status_code=500)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'attachment; filename="agentic-software-delivery-learn-book.pdf"',
            "X-Learn-Book-Generated-At": generated_at,
            "X-Learn-Book-Cache": "fresh" if is_fresh else "cached",
        },
    )


async def get_run(request: Request):
    run = RUNS.get(request.path_params["run_id"])
    if run is None:
        return JSONResponse({"error": "no such run"}, status_code=404)
    return JSONResponse({
        "id": run.id, "status": run.status,
        "events": run.events, "result": run.result_text,
    })


async def _generate_run_events(run: "Run", is_disconnected):
    """is_disconnected: async callable, () -> bool (normally
    request.is_disconnected). Extracted from stream_events as a top-level
    function so this exact termination logic — the thing that was
    actually broken — can be driven directly in a test with a fake Run
    and a fake is_disconnected, without needing a real ASGI request."""
    sent = 0
    while True:
        if await is_disconnected():
            break
        new_events, sent = run.events_from(sent)
        for evt in new_events:
            yield {"event": evt["type"], "data": json.dumps(evt)}
        if _run_is_terminal(run) and not new_events:
            break
        await asyncio.sleep(0.3)


async def stream_events(request: Request):
    run = RUNS.get(request.path_params["run_id"])
    if run is None:
        return JSONResponse({"error": "no such run"}, status_code=404)

    return EventSourceResponse(_generate_run_events(run, request.is_disconnected))


@owner_auth.require_owner
async def decide(request: Request):
    run = RUNS.get(request.path_params["run_id"])
    if run is None:
        return JSONResponse({"error": "no such run"}, status_code=404)

    body = await request.json()
    edit_id = body.get("edit_id")
    decision = body.get("decision")
    if decision not in ("approve", "reject"):
        return JSONResponse({"error": "decision must be 'approve' or 'reject'"}, status_code=400)

    pending = run.pending_approvals.get(edit_id)
    if pending is None:
        return JSONResponse({"error": "no pending approval for that edit_id"}, status_code=404)

    pending.put(decision)
    return JSONResponse({"ok": True})


async def get_run_traces(request: Request):
    """Local/dev: spans recorded in this process for one run (in-memory
    buffer, lost on restart -- not a production APM)."""
    return JSONResponse({"run_id": request.path_params["run_id"],
                         "spans": tracing.spans_for_run(request.path_params["run_id"])})


# RELIABILITY P0 INCIDENT (2026-09-13): build_dashboard_snapshot()/
# build_sessions_snapshot()/session_history.list_sessions()/
# get_session_detail() all make real synchronous psycopg2 queries against
# the remote event-ledger Postgres (over its public TCP proxy). Calling
# them directly inside an `async def` route handler runs them ON the
# single asyncio event loop -- a real incident, found live this session,
# proved this: right after a routine platform-backend deploy, /api/
# dashboard hung indefinitely (confirmed via `curl -v`: TCP+TLS connect
# succeeded, request fully sent, then zero bytes received even after
# 30s), and — far more seriously — EVERY other route on the same
# service (/workbench, the custom domain, everything) was simultaneously
# unreachable too, even though `railway logs` showed a clean, error-free
# startup. A production redeploy incidentally recovered general
# reachability, but /api/dashboard alone kept reproducing the same
# indefinite hang afterward — consistent with one slow/stuck synchronous
# DB call blocking the entire single-threaded event loop for ALL
# concurrent requests, not just its own. This plausibly also explains
# the earlier, never-root-caused PRODUCTION-TRANSIENT-502-OBSERVATION
# (docs/ACTION_QUEUE.json) observed under concurrent Playwright load.
# Fix: run each of these four handlers' real work in Starlette's thread
# pool (run_in_threadpool) so a slow/stuck DB call can only ever block
# ITS OWN request, never the whole service.

async def get_dashboard_data(request: Request):
    return JSONResponse(await run_in_threadpool(dashboard_data.build_dashboard_snapshot))


async def dashboard_page(request: Request):
    return FileResponse(str(WEB_DIR / "dashboard.html"))


@owner_auth.require_owner
async def get_sessions_data(request: Request):
    include_test_data = request.query_params.get("include_test_data") == "1"
    return JSONResponse(await run_in_threadpool(sessions_data.build_sessions_snapshot, include_test_data))


# --- Per-team gateway keys (2026-11-29) -------------------------------------------
# Owner-only key admin; a team key lets its holder call the gateway within that
# team's policy (agent/gateway_teams.json), under the platform-wide ceiling.

_TEAM_CALL_REFUSAL_STATUS = {
    "UNKNOWN_TEAM": 403, "MODEL_NOT_ALLOWED_FOR_TEAM": 403, "PURPOSE_NOT_ALLOWED_FOR_TEAM": 403,
    "TEAM_RATE_LIMITED": 429, "TEAM_DAILY_CAP_REACHED": 429, "RATE_LIMITED": 429,
    "DAILY_CAP_REACHED": 429, "RUN_CAP_REACHED": 429, "REQUEST_CAP_REACHED": 400,
    "BUDGET_STORE_UNAVAILABLE": 503,
}


async def gateway_keys_create(request: Request):
    import gateway_teams
    if not owner_auth.is_owner(request.headers):
        return JSONResponse({"error": "creating team keys needs the owner token"}, status_code=403)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return JSONResponse({"error": "body must be JSON"}, status_code=400)
    team, label = (body or {}).get("team"), (body or {}).get("label")
    if not isinstance(team, str) or (label is not None and (not isinstance(label, str) or len(label) > 80)):
        return JSONResponse({"error": "team (string) required; label optional, at most 80 characters"}, status_code=400)
    try:
        key = await run_in_threadpool(gateway_teams.create_key, team, label)
    except gateway_teams.TeamError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except budget_store.StoreUnavailable as exc:
        return JSONResponse({"error": str(exc)}, status_code=503)
    return JSONResponse({"team": team, "label": label, "key": key,
                         "note": "Shown once. Only a SHA-256 hash is stored; a lost key must be revoked and replaced."})


async def gateway_keys_list(request: Request):
    import gateway_teams
    if not owner_auth.is_owner(request.headers):
        return JSONResponse({"error": "listing team keys needs the owner token"}, status_code=403)
    try:
        return JSONResponse({"keys": await run_in_threadpool(gateway_teams.list_keys)})
    except budget_store.StoreUnavailable as exc:
        return JSONResponse({"error": str(exc)}, status_code=503)


async def gateway_keys_revoke(request: Request):
    import gateway_teams
    if not owner_auth.is_owner(request.headers):
        return JSONResponse({"error": "revoking team keys needs the owner token"}, status_code=403)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return JSONResponse({"error": "body must be JSON"}, status_code=400)
    key = (body or {}).get("key")
    if not isinstance(key, str):
        return JSONResponse({"error": "key required"}, status_code=400)
    try:
        return JSONResponse({"revoked": await run_in_threadpool(gateway_teams.revoke, key)})
    except budget_store.StoreUnavailable as exc:
        return JSONResponse({"error": str(exc)}, status_code=503)


async def gateway_team_call(request: Request):
    """One gateway call authorised by a team key (X-Team-Key). Every limit is
    the team's own, checked in the same transaction as the platform ceiling."""
    import gateway_teams
    import reasoning_gateway
    try:
        team = await run_in_threadpool(gateway_teams.resolve, request.headers.get("x-team-key"))
    except budget_store.StoreUnavailable as exc:
        return JSONResponse({"error": f"{exc}; refusing rather than running unchecked"}, status_code=503)
    if team is None:
        return JSONResponse({"error": "a valid, unrevoked X-Team-Key is required"}, status_code=401)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return JSONResponse({"error": "body must be JSON"}, status_code=400)
    body = body or {}
    purpose, system, message = body.get("purpose"), body.get("system", ""), body.get("message")
    max_tokens, model = body.get("max_tokens", 512), body.get("model", "claude-sonnet-5-5")
    if not (isinstance(purpose, str) and isinstance(system, str) and isinstance(message, str)
            and isinstance(model, str) and isinstance(max_tokens, int) and not isinstance(max_tokens, bool)):
        return JSONResponse({"error": "purpose, message (strings) required; system, model strings; max_tokens integer"},
                            status_code=400)
    if not (1 <= max_tokens <= 2000) or len(message) > 20000 or len(system) > 20000:
        return JSONResponse({"error": "max_tokens must be 1-2000; system and message at most 20000 characters"},
                            status_code=400)
    result = await run_in_threadpool(lambda: reasoning_gateway.call(
        purpose=purpose, system_prompt=system, user_message=message, max_tokens=max_tokens,
        model=model, team=team, enforce_budget=True))
    if not result.get("model_called"):
        reason = result.get("denial_reason") or "refused"
        code = next((v for k, v in _TEAM_CALL_REFUSAL_STATUS.items() if reason.startswith(f"BUDGET_{k}:")), 403)
        return JSONResponse({"team": team, "refused": reason}, status_code=code)
    return JSONResponse({"team": team, "text": result["text"], "usage": result.get("usage")})


async def budget_status(request: Request):
    """Remaining durable budget for the Usage page. Read-only, counts and caps
    only -- no visitor identities. Gateway dollars are reserved worst-case
    estimates until a call settles to its measured cost."""
    def build():
        tri, si = triage_budget.status(), si_budget.status()
        tri_left = None if tri["calls_today"] is None else max(tri["daily_max"] - tri["calls_today"], 0)
        si_left = None if si["answers_today"] is None else max(si["daily_max_answers"] - si["answers_today"], 0)
        store = budget_store.backend()
        return {
            "gateway": gateway_budget.status(),
            "gateway_teams": gateway_budget.team_status(),
            "triage": {**tri, "calls_remaining": tri_left},
            "standing_interview": {
                "answers_today": si["answers_today"],
                "daily_max_answers": si["daily_max_answers"],
                "answers_remaining": si_left},
            "proxy_mode": "litellm-proxy" if litellm_route.enabled() else "direct-anthropic",
            "durable": True,
            # 2026-11-26: where the caps live. postgres = survives redeploys and
            # is shared by replicas; sqlite = survives a restart only.
            "store": store,
            "survives_redeploy": store == "postgres",
        }
    return JSONResponse(await run_in_threadpool(build))


async def usage_page(request: Request):
    """Serves the Usage SPA shell for both the main history view (/usage)
    and a dedicated session detail route (/usage/session/{id}) — the
    client-side router (usage.js) decides which to render based on
    window.location.pathname, fetching real data from the API routes
    below rather than the server pre-resolving it into the HTML."""
    return FileResponse(str(WEB_DIR / "usage.html"))


async def showcase_page(request: Request):
    """Job-specific showcase renderer (docs/PORTFOLIO_CAPABILITIES.yaml +
    showcases/<slug>/showcase.yaml). Deliberately NOT linked from the
    public top-nav (same treatment as /control-plane) — reachable by
    direct URL only, pending an explicit Owner decision on public linking
    given the 2026-09-13 Profile privacy precedent (see docs/COMPANY_VISION.md)."""
    slug = request.path_params.get("slug", "")
    if slug not in showcase_data.list_showcase_slugs():
        return PlainTextResponse(f"404 — no showcase found for '{slug}'", status_code=404)
    return FileResponse(str(WEB_DIR / "showcase.html"))


async def get_showcase_data(request: Request):
    slug = request.path_params.get("slug", "")
    try:
        showcase = await run_in_threadpool(showcase_data.load_showcase, slug)
    except showcase_data.ShowcaseNotFoundError:
        return JSONResponse({"error": f"no showcase found for '{slug}'"}, status_code=404)
    return JSONResponse(showcase)


async def get_interview_walkthrough_data(request: Request):
    """Additive to the Showcase page (docs/INTERVIEW_WALKTHROUGH.yaml) --
    same file-I/O-off-the-event-loop discipline as get_showcase_data,
    see AEQ-010."""
    walkthrough = await run_in_threadpool(interview_walkthrough_data.load_interview_walkthrough)
    return JSONResponse(walkthrough)


async def eval_page(request: Request):
    """Public retrieval-eval page: renders agent/web/eval-results.json, the
    static snapshot written by agent/publish_eval_results.py from the
    unchanged agent/eval_runner.py. Static file only -- no eval runs on
    request."""
    return FileResponse(str(WEB_DIR / "eval.html"))


async def triage_evidence_page(request: Request):
    """Public triage evidence page: renders agent/web/triage-evidence.json
    (agent/publish_triage_results.py). Static file only -- never calls the
    triage reproduce/reset endpoints."""
    return FileResponse(str(WEB_DIR / "triage-evidence.html"))


async def ask_codebase_page(request: Request):
    """Public, read-only 'Ask the Codebase' page. See agent/ask_codebase.py
    for the full design rationale (zero LLM calls, fixed curated corpus,
    structural security boundary)."""
    return FileResponse(str(WEB_DIR / "ask-codebase.html"))


async def ask_codebase_examples_page(request: Request):
    """Recorded answers to Ask the Codebase's example questions:
    agent/web/ask-codebase-examples.json from
    agent/publish_ask_codebase_examples.py. Static; no query runs here."""
    return FileResponse(str(WEB_DIR / "ask-codebase-examples.html"))


async def recruiters_page(request: Request):
    """'For Recruiters': what 13 real AI Engineer postings ask for, mapped to
    where this platform shows it, with honest gaps. Static page rendered from
    agent/web/recruiters.json (agent/publish_recruiters_page.py). In the top
    nav as "For Recruiters" since Automation Sprint 4 (Owner decision)."""
    return FileResponse(str(WEB_DIR / "recruiters.html"))


async def build_story_page(request: Request):
    """Build story (2026-11-28, owner decision PD-013): git history, roles, cost, rework."""
    return FileResponse(str(WEB_DIR / "build-story.html"))


async def ai_radar_page(request: Request):
    """AI radar (2026-11-28): adopt / trial / assess / hold, with running vs latest versions."""
    return FileResponse(str(WEB_DIR / "ai-radar.html"))


async def ai_radar_api(request: Request):
    import ai_radar
    return JSONResponse(await run_in_threadpool(ai_radar.view))


async def how_i_build_page(request: Request):
    """How the platform is built with an AI coding agent (2026-11-28): the
    rules, the checks, real defects they caught, and the agent's own cost.
    Every claim links to a file or pull request (agent/test_how_i_build_page.py)."""
    return FileResponse(str(WEB_DIR / "how-i-build.html"))


async def kraken_page(request: Request):
    """Kraken AI Foundations map (2026-11-26, Owner-approved). Unlisted: not in
    the nav, robots noindex. Quotes are verbatim from the posting captured in
    agent/fixtures/kraken_ai_foundations_posting_2026-11-26.txt (tested)."""
    return FileResponse(str(WEB_DIR / "kraken.html"))


async def interviewer_page(request: Request):
    """Interviewer Brief: one page for the technical interviewer (post-HR).
    Live proof cards (Workbench, Triage, evals, Ask Codebase, honest gaps,
    live platform). Not the HR posting map (/recruiters) and not Standing
    Interview Q&A. Automation Sprint 14 (Owner decision)."""
    return FileResponse(str(WEB_DIR / "interviewer.html"))

async def applications_page(request: Request):
    """Owner-facing Applications Review (Automation Sprint 11). Direct URL
    only — not in public nav. Requires ?k= matching APPLICATIONS_REVIEW_TOKEN.
    Wrong or missing key → plain 404, no hint."""
    if not _applications_review_authorized(request):
        return PlainTextResponse("404 Not Found", status_code=404)
    return FileResponse(str(WEB_DIR / "applications.html"))


async def applications_json(request: Request):
    """Baked pack data for /applications. Same gate as the HTML page."""
    if not _applications_review_authorized(request):
        return PlainTextResponse("404 Not Found", status_code=404)
    # The pack file is local-only since 2026-10-21 (gitignored, never deployed
    # from the repository); without it this route is simply absent.
    if not (WEB_DIR / "applications.json").is_file():
        return PlainTextResponse("404 Not Found", status_code=404)
    return FileResponse(str(WEB_DIR / "applications.json"), media_type="application/json")


async def applications_pdf(request: Request):
    """CV PDFs for /applications. Same gate — files contain owner phone."""
    if not _applications_review_authorized(request):
        return PlainTextResponse("404 Not Found", status_code=404)
    name = request.path_params.get("name") or ""
    # Basename only; reject path traversal.
    safe = Path(name).name
    if not safe or safe != name or ".." in name or "/" in name or "\\" in name:
        return PlainTextResponse("404 Not Found", status_code=404)
    if not safe.endswith(".pdf"):
        return PlainTextResponse("404 Not Found", status_code=404)
    target = APPLICATIONS_PDF_DIR / safe
    if not target.is_file():
        return PlainTextResponse("404 Not Found", status_code=404)
    return FileResponse(str(target), media_type="application/pdf", filename=safe)


async def applications_approve(request: Request):
    """Owner one-tap Approve on Applications Review (Automation Sprint 13).

    Records owner_approved + approved_at and enqueues pending_apply.
    Does NOT submit any application to an employer from this process.
    """
    if not _applications_review_authorized(request):
        return PlainTextResponse("404 Not Found", status_code=404)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "JSON body required"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "JSON object required"}, status_code=400)
    pack_id = (body.get("pack_id") or "").strip()
    if not pack_id:
        return JSONResponse({"error": "pack_id is required"}, status_code=400)

    def _approve():
        pack = applications_apply_queue.load_pack_by_id(
            WEB_DIR / "applications.json", pack_id
        )
        if pack is None:
            return None, "unknown pack_id"
        item = applications_apply_queue.record_owner_approve(pack)
        return item, None

    item, err = await run_in_threadpool(_approve)
    if err == "unknown pack_id":
        return JSONResponse({"error": "unknown pack_id"}, status_code=404)
    return JSONResponse({"ok": True, "item": item, "applied": False})


async def applications_queue(request: Request):
    """Apply queue for Owner UI status + Mahadeva handoff. Same ?k= gate."""
    if not _applications_review_authorized(request):
        return PlainTextResponse("404 Not Found", status_code=404)
    data = await run_in_threadpool(applications_apply_queue.load_queue)
    return JSONResponse(data)


async def applications_queue_update(request: Request):
    """Mahadeva updates queue status/proof after (or while) applying.

    Still gated by APPLICATIONS_REVIEW_TOKEN. Never creates Owner Approve.
    Never applies from this handler — proof/status only.
    """
    if not _applications_review_authorized(request):
        return PlainTextResponse("404 Not Found", status_code=404)
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "JSON body required"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "JSON object required"}, status_code=400)
    pack_id = (body.get("pack_id") or "").strip()
    if not pack_id:
        return JSONResponse({"error": "pack_id is required"}, status_code=400)
    status = body.get("status")
    proof = body.get("proof")
    error = body.get("error")
    notes = body.get("notes")

    def _update():
        return applications_apply_queue.update_item(
            pack_id, status=status, proof=proof, error=error, notes=notes
        )

    try:
        item = await run_in_threadpool(_update)
    except KeyError:
        return JSONResponse({"error": "unknown pack_id"}, status_code=404)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return JSONResponse({"ok": True, "item": item})


async def standing_interview_page(request: Request):
    """Standing Interview v0. Typed question in, first-person answer out,
    grounded only in the private corpus. See agent/standing_interview.py for
    why it does not reuse Ask the Codebase's retrieval path."""
    return FileResponse(str(WEB_DIR / "standing-interview.html"))


async def standing_interview_status(request: Request):
    """Whether this instance can answer at all. The nav uses this to hide the
    entry when no corpus shipped -- a nav link to a page that cannot answer is
    worse than no link, and the Owner made that an explicit condition. Exposes
    only counts and book ids, never corpus content."""
    return JSONResponse(await run_in_threadpool(standing_interview.corpus_status))


def _visitor_key(request) -> str:
    """Best available identity for rate limiting -- deliberately not a
    fingerprint.

    Railway terminates TLS in front of the app, so request.client.host is the
    proxy. X-Forwarded-For's FIRST entry is the original client. Honest limit:
    that header is client-supplied and can be spoofed, so the per-visitor
    limit degrades against a determined attacker. That is precisely why
    si_budget also enforces a DAILY BUDGET that does not depend on identity at
    all.
    """
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",")[0].strip()[:64]
    client = getattr(request, "client", None)
    return (getattr(client, "host", None) or "unknown")[:64]


def _triage_model_budget(handler):
    """Automation Sprint 4: every Triage Lab request that makes a paid model
    call (diagnose, generate-candidate-patch; all three scenarios) reserves
    one call from triage_budget BEFORE the handler runs. Refusals are 429s
    with Retry-After and never reach the model. The owner token exempts a
    request from the per-visitor limits, never from the global daily cap."""
    @functools.wraps(handler)
    async def budgeted(request):
        verdict = triage_budget.check_and_reserve(
            _visitor_key(request),
            exempt_from_visitor_limits=owner_auth.is_owner(request.headers))
        if not verdict["allowed"]:
            return JSONResponse(
                {"error": verdict["message"], "outcome": verdict["status"].lower()},
                status_code=429, headers={"Retry-After": str(verdict["retry_after"])})
        return await handler(request)
    budgeted.model_budgeted = True
    return budgeted


async def standing_interview_ask(request: Request):
    """Real retrieval + a real model call, both CPU/IO-bound, so both run off
    the event loop (AEQ-010: a sync call left on the loop froze the service).

    Every non-answer is logged for review. A refusal is a coverage signal and
    it is the cheapest one available -- dropping it would throw away the main
    thing v0 exists to learn."""
    body = await request.json()
    question = (body.get("question") or "").strip()[:500]
    if not question:
        return JSONResponse({"error": "question is required"}, status_code=400)

    # Spend protection, checked BEFORE the model call. This endpoint is a
    # public POST with no auth and every request is billed; the Workbench has
    # had a cooldown and a daily cap for months and this had neither. See
    # agent/si_budget.py for the numbers and their honest limitations.
    # Operator tooling (the acceptance gate) is not a visitor and must not be
    # budgeted as one -- a deploy runs 30 questions against a 25/day visitor
    # ceiling, so the cap made this project's own deploy verification
    # impossible to run. Inert unless SI_OPERATOR_TOKEN is set; see si_budget.
    operator = await run_in_threadpool(si_budget.is_operator, request.headers)
    visitor = _visitor_key(request)
    verdict = {"allowed": True} if operator else await run_in_threadpool(
        si_budget.check, visitor)
    if not verdict["allowed"]:
        return JSONResponse(
            {"answer": verdict["message"], "grounded": False,
             "outcome": verdict["status"].lower()},
            status_code=429,
            headers={"Retry-After": str(verdict["retry_after"])})

    result = await run_in_threadpool(standing_interview.answer, question)

    # Count only what actually reached the model. A refusal decided before any
    # model call costs nothing, so charging it against a visitor's allowance
    # would let two private questions lock out a real recruiter.
    if result.get("outcome") not in ("private_topic", "no_model", "model_unavailable"):
        # Recorded even for an operator. The exemption is from the per-visitor
        # LIMITS, not from the accounting -- a gate run spends real money and
        # the Owner's spend figure must include it, or the number lies.
        await run_in_threadpool(si_budget.record_answer,
                                "operator" if operator else visitor)

    if not result.get("grounded") or result.get("outcome") != "answered":
        await run_in_threadpool(
            _log_si_event, "standing_interview_refusal", question, result)

    # The interviewer sees the answer and nothing else -- no scores, no book
    # ids, no excerpts. `outcome` is included only so the page can render the
    # Dissatisfied control appropriately; it names no source.
    return JSONResponse({"answer": result["answer"],
                         "grounded": bool(result.get("grounded")),
                         "outcome": result.get("outcome")})


async def standing_interview_feedback(request: Request):
    """A human said the answer was wrong or weak. More expensive than a
    refusal: retrieval found something and the answer still missed."""
    body = await request.json()
    question = (body.get("question") or "").strip()[:500]
    answer_text = (body.get("answer") or "").strip()[:2000]
    if not question:
        return JSONResponse({"error": "question is required"}, status_code=400)
    await run_in_threadpool(
        _log_si_event, "standing_interview_dissatisfied", question,
        {"outcome": "dissatisfied", "answer": answer_text})
    return JSONResponse({"saved": True})


def _log_si_event(event_type: str, question: str, result: dict) -> None:
    """Write-through to the durable ledger; never raises into the request.
    event_ledger.record_event already spools locally when the remote is
    unreachable, so a telemetry outage degrades rather than loses the row."""
    try:
        import event_ledger
        event_ledger.record_event(
            event_type,
            source="standing_interview",
            activity_class="PRODUCT_RUNTIME",
            status=result.get("outcome"),
            payload={
                "question": question,
                "outcome": result.get("outcome"),
                "best_score": result.get("best_score"),
                "scope": result.get("scope"),
                "answer": result.get("answer"),
                "leaks": result.get("leaks"),
                # Sprint 12: a voice_rejected row without these is an
                # unexplained refusal in the queue -- the exact shape that
                # made the Sprint 11 generic-Kafka defect expensive to find.
                # leaks was recorded and that is the only reason that row was
                # diagnosable; do the same for the voice gate.
                "voice_violations": result.get("voice_violations"),
                "retry_violations": result.get("retry_violations"),
                # Sprint 13: which employer the attribution matrix put in the
                # lead (and which it excluded), so a refusal or Dissatisfied
                # click can be read against the policy that shaped it.
                "policy": result.get("policy"),
                # Sprint 13: the model's own refused text (leak_blocked,
                # voice_rejected, model-declined), truncated. The ledger is
                # private and already redacted at envelope build time.
                "model_reply": result.get("model_reply"),
            },
        )
    except Exception:  # noqa: BLE001 - review logging must never break an answer
        pass


def _traced_call(trace_id: str, fn, *args):
    """Run fn(*args) with every span it opens tagged with trace_id."""
    token = tracing.bind_run_id(trace_id)
    try:
        return fn(*args)
    finally:
        tracing.unbind_run_id(token)


async def ask_codebase_api(request: Request):
    """GET-only, idempotent, no request body -- the query is the only
    input, already bounded (agent/ask_codebase.MAX_QUERY_LEN) before any
    retrieval work happens. embed_query() does real local CPU work
    (~seconds, not milliseconds -- confirmed by direct measurement), so
    this runs off the event loop exactly like every other CPU-bound
    handler in this file (see AEQ-010 -- a sync call left on the loop
    froze the entire service under real load)."""
    query = request.query_params.get("q", "")
    # The role is NOT client-controllable here: this endpoint is public and
    # unauthenticated, so any role/header/param a caller sends is ignored and
    # the role is hard-wired to `public`. Elevated roles exist only as a
    # function argument (tests/evals) until real authentication exists.
    # Trace (2026-11-26): each answer gets its own trace id, bound inside the
    # worker thread so every span of this request carries it. /traces/{id}
    # then returns the waterfall the page draws. In-memory, per process.
    trace_id = "ask-" + uuid.uuid4().hex[:12]
    result = await run_in_threadpool(_traced_call, trace_id, ask_codebase.ask, query, "public")
    result["trace_id"] = trace_id
    return JSONResponse(result)


# --- AI Usage Intelligence (2026-11-28) -------------------------------------
# Thin wrappers over usage_intel.api (pure, tested without a server). Without
# the owner token a caller is a demo viewer: demo dataset only, read only.
from usage_intel import api as usage_api  # noqa: E402

_USAGE_VIEWS = {"overview": usage_api.overview, "breakdown": usage_api.breakdown,
                "sessions": usage_api.sessions, "recommendations": usage_api.recommendations,
                "models": usage_api.models, "learning": usage_api.learning_view}


def _usage_error(exc):
    return JSONResponse({"error": exc.message}, status_code=exc.status)


async def ai_usage_view(request: Request):
    fn = _USAGE_VIEWS.get(request.path_params["view"])
    if fn is None:
        return JSONResponse({"error": "unknown view"}, status_code=404)
    principal = usage_api.principal_for(owner_auth.is_owner(request.headers))
    params = dict(request.query_params)
    try:
        return JSONResponse(await run_in_threadpool(fn, principal, params))
    except usage_api.ApiError as exc:
        return _usage_error(exc)


async def ai_usage_session(request: Request):
    principal = usage_api.principal_for(owner_auth.is_owner(request.headers))
    try:
        return JSONResponse(await run_in_threadpool(usage_api.session_detail, principal,
                                                    dict(request.query_params), request.path_params["session_id"]))
    except usage_api.ApiError as exc:
        return _usage_error(exc)


async def ai_usage_meta(request: Request):
    return JSONResponse(usage_api.meta())


async def _ai_usage_write(request: Request, fn):
    principal = usage_api.principal_for(owner_auth.is_owner(request.headers))
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return JSONResponse({"error": "body must be JSON"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "body must be a JSON object"}, status_code=400)
    try:
        return JSONResponse(await run_in_threadpool(fn, principal, body))
    except usage_api.ApiError as exc:
        return _usage_error(exc)


async def ai_usage_record_outcome(request: Request):
    return await _ai_usage_write(request, usage_api.record_outcome)


async def ai_usage_record_learning(request: Request):
    return await _ai_usage_write(request, usage_api.record_learning)


async def ai_usage_page(request: Request):
    return FileResponse(str(WEB_DIR / "ai-usage.html"))


# --- GitHub knowledge pipeline (2026-11-26) ---------------------------------
# Pull requests and issues of this repository, synced into a small index with
# freshness on every hit (agent/github_knowledge.py). Public data only, no
# model call. The sync thread starts at boot when GITHUB_KNOWLEDGE_SYNC=1
# (production), otherwise on the first request, so tests never pay for it.
_github_sync_started = threading.Lock()
_github_sync_thread = None


def _ensure_github_sync():
    global _github_sync_thread
    with _github_sync_started:
        if _github_sync_thread is None:
            _github_sync_thread = github_knowledge.start_background_sync()


async def github_knowledge_status(request: Request):
    _ensure_github_sync()
    return JSONResponse(github_knowledge.STORE.status())


async def ask_github_api(request: Request):
    """Retrieval over synced PRs/issues. Same query bounds as Ask the Codebase."""
    _ensure_github_sync()
    try:
        query = ask_codebase.validate_query(request.query_params.get("q", ""))
    except ask_codebase.InvalidQuery as exc:
        return JSONResponse({"error": str(exc), "results": []}, status_code=400)

    def run():
        _, embed_query = github_knowledge._embed_fns()  # noqa: SLF001
        return {"results": github_knowledge.search(github_knowledge.STORE, query, embed_query),
                "status": github_knowledge.STORE.status()}
    return JSONResponse(await run_in_threadpool(run))


# --- Incident Triage & Repair Lab, Scenario A -------------------------------
#
# Every handler below is a thin, honest pass-through to agent/
# triage_execution.py's real server-to-server calls into the Customer
# App's real /internal/triage/scenario-a/* endpoints (see
# app/src/main/java/com/example/customer/triage/) -- never a scripted or
# fabricated response. run_in_threadpool for the same reason as every
# other real-I/O handler in this file (see the RELIABILITY P0 note
# above): none of these calls may ever block the event loop for other
# requests.

async def triage_page(request: Request):
    return FileResponse(str(WEB_DIR / "triage.html"))


async def triage_reset(request: Request):
    try:
        return JSONResponse(await run_in_threadpool(triage_execution.reset_scenario))
    except triage_execution.TriageExecutionError as e:
        return JSONResponse({"error": str(e)}, status_code=502)


async def triage_reproduce(request: Request):
    try:
        return JSONResponse(await run_in_threadpool(triage_execution.reproduce_scenario))
    except triage_execution.TriageExecutionError as e:
        return JSONResponse({"error": str(e)}, status_code=502)


@_triage_model_budget
async def triage_diagnose(request: Request):
    body = await request.json()
    reproduction_result = body.get("reproduction_result") or {}
    result = await run_in_threadpool(triage_execution.diagnose, reproduction_result)
    return JSONResponse(result)


async def triage_patch(request: Request):
    return JSONResponse(await run_in_threadpool(triage_execution.get_patch_diff))


@_triage_model_budget
async def triage_generate_candidate(request: Request):
    """Real, on-demand candidate-patch generation: a SECOND Claude call
    (distinct from diagnose) writes the actual fix given the real
    defective file + real evidence -- never told the answer -- then the
    result is applied and compiled in an isolated workspace, never the
    real repository. Two real API-cost-bearing steps in one request, so
    this is only ever triggered by an explicit user click, never
    automatically."""
    body = await request.json()
    reproduction_result = body.get("reproduction_result") or {}
    generation = await run_in_threadpool(triage_execution.generate_candidate_patch, reproduction_result)
    if not generation.get("generated"):
        return JSONResponse({"generation": generation, "verification": None})
    verification = await run_in_threadpool(triage_execution.apply_and_verify_candidate, generation["candidate_source"])
    if verification.get("status") == "COMPILE_VERIFIED":
        triage_promotion.record_verified_candidate(
            "a", "com/example/customer/service/ContractPlanService.java",
            triage_execution._BUGGY_FULL_FILE, generation["candidate_source"], verification.get("diff", ""))
    return JSONResponse({"generation": generation, "verification": verification})


async def triage_verify(request: Request):
    return JSONResponse(await run_in_threadpool(triage_execution.verify_fix))


async def triage_approve(request: Request):
    """The scenario's one HUMAN APPROVAL REQUIRED action. Requires real
    ADMIN persona credentials (admin1/admin2 + the public demo password,
    the same credentials the Customer App's own login already documents
    publicly) -- verified server-to-server against the Customer App's
    real /auth/login, never trusted from the request alone. An
    anonymous/USER-role attempt is rejected with the real 401/403 the
    Customer App itself returns, surfaced honestly rather than silently
    downgraded to a generic error."""
    body = await request.json()
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    if not username or not password:
        return JSONResponse({"error": "admin username and password are required to approve"}, status_code=400)
    try:
        result = await run_in_threadpool(triage_execution.approve_scenario, username, password)
        return JSONResponse(result)
    except triage_execution.ApprovalAuthError as e:
        return JSONResponse({"error": str(e)}, status_code=401)
    except triage_execution.TriageExecutionError as e:
        return JSONResponse({"error": str(e)}, status_code=502)


async def triage_promotion_status(request: Request):
    """Read-only: whether a real, genuinely COMPILE_VERIFIED AI-generated
    candidate is currently available to promote for this scenario --
    hashes/preview only, see triage_promotion.get_verified_candidate_summary's
    own docstring for why the full source is never re-exposed here."""
    summary = await run_in_threadpool(triage_promotion.get_verified_candidate_summary, "a")
    return JSONResponse(summary or {"available": False})


@owner_auth.require_owner
async def triage_promote(request: Request):
    """PROMOTE TO PRODUCTION -- the scenario's second, higher-stakes HUMAN
    APPROVAL REQUIRED action (distinct from the isolated-scenario approve
    above): real ADMIN credentials -> real isolated-workspace clone ->
    the exact server-held verified candidate (never client-supplied
    content) -> real commit to a dedicated branch -> real push attempt ->
    real Railway deploy of the real Customer App -> real deployment-
    identity confirmation -> real re-run of the same reproduction against
    the now-updated production. See triage_promotion.py's own docstring
    for the full approval-binding and fail-closed design."""
    body = await request.json()
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    if not username or not password:
        return JSONResponse({"error": "admin username and password are required to promote"}, status_code=400)
    try:
        result = await run_in_threadpool(triage_promotion.promote_verified_candidate, "a", username, password)
        return JSONResponse(result)
    except triage_promotion.PromotionError as e:
        return JSONResponse({"error": str(e)}, status_code=409)


# --- Incident Triage & Repair Lab, Scenario B --------------------------------
#
# Same shape as every Scenario A handler above (reused engine, per the
# flagship-completion task's explicit "do NOT create separate
# orchestration" instruction) -- only the target functions in
# agent/triage_execution.py differ.

async def triage_page_b(request: Request):
    return FileResponse(str(WEB_DIR / "triage-b.html"))


async def triage_reset_b(request: Request):
    try:
        return JSONResponse(await run_in_threadpool(triage_execution.reset_scenario_b))
    except triage_execution.TriageExecutionError as e:
        return JSONResponse({"error": str(e)}, status_code=502)


async def triage_reproduce_b(request: Request):
    try:
        return JSONResponse(await run_in_threadpool(triage_execution.reproduce_scenario_b))
    except triage_execution.TriageExecutionError as e:
        return JSONResponse({"error": str(e)}, status_code=502)


@_triage_model_budget
async def triage_diagnose_b(request: Request):
    body = await request.json()
    reproduction_result = body.get("reproduction_result") or {}
    result = await run_in_threadpool(triage_execution.diagnose_b, reproduction_result)
    return JSONResponse(result)


async def triage_reference_b(request: Request):
    return JSONResponse(await run_in_threadpool(triage_execution.get_reference_b))


@_triage_model_budget
async def triage_generate_candidate_b(request: Request):
    body = await request.json()
    reproduction_result = body.get("reproduction_result") or {}
    generation = await run_in_threadpool(triage_execution.generate_candidate_patch_b, reproduction_result)
    if not generation.get("generated"):
        return JSONResponse({"generation": generation, "verification": None})
    verification = await run_in_threadpool(triage_execution.apply_and_verify_candidate_b, generation["candidate_source"])
    if verification.get("status") == "COMPILE_VERIFIED":
        triage_promotion.record_verified_candidate(
            "b", "com/example/customer/triage/TriageScenarioBService.java",
            triage_execution._BUGGY_FULL_FILE_B, generation["candidate_source"], verification.get("diff", ""))
    return JSONResponse({"generation": generation, "verification": verification})


async def triage_verify_b(request: Request):
    return JSONResponse(await run_in_threadpool(triage_execution.verify_fix_b))


async def triage_approve_b(request: Request):
    body = await request.json()
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    if not username or not password:
        return JSONResponse({"error": "admin username and password are required to approve"}, status_code=400)
    try:
        result = await run_in_threadpool(triage_execution.approve_scenario_b, username, password)
        return JSONResponse(result)
    except triage_execution.ApprovalAuthError as e:
        return JSONResponse({"error": str(e)}, status_code=401)
    except triage_execution.TriageExecutionError as e:
        return JSONResponse({"error": str(e)}, status_code=502)


async def triage_promotion_status_b(request: Request):
    summary = await run_in_threadpool(triage_promotion.get_verified_candidate_summary, "b")
    return JSONResponse(summary or {"available": False})


@owner_auth.require_owner
async def triage_promote_b(request: Request):
    """See triage_promote's docstring -- identical shape, Scenario B."""
    body = await request.json()
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    if not username or not password:
        return JSONResponse({"error": "admin username and password are required to promote"}, status_code=400)
    try:
        result = await run_in_threadpool(triage_promotion.promote_verified_candidate, "b", username, password)
        return JSONResponse(result)
    except triage_promotion.PromotionError as e:
        return JSONResponse({"error": str(e)}, status_code=409)


# --- Incident Triage & Repair Lab, Scenario C --------------------------------
#
# Same shape as Scenarios A/B above (reused engine) -- only the target
# functions in agent/triage_execution.py differ.

async def triage_page_c(request: Request):
    return FileResponse(str(WEB_DIR / "triage-c.html"))


async def triage_reset_c(request: Request):
    try:
        return JSONResponse(await run_in_threadpool(triage_execution.reset_scenario_c))
    except triage_execution.TriageExecutionError as e:
        return JSONResponse({"error": str(e)}, status_code=502)


async def triage_reproduce_c(request: Request):
    try:
        return JSONResponse(await run_in_threadpool(triage_execution.reproduce_scenario_c))
    except triage_execution.TriageExecutionError as e:
        return JSONResponse({"error": str(e)}, status_code=502)


@_triage_model_budget
async def triage_diagnose_c(request: Request):
    body = await request.json()
    reproduction_result = body.get("reproduction_result") or {}
    result = await run_in_threadpool(triage_execution.diagnose_c, reproduction_result)
    return JSONResponse(result)


async def triage_reference_c(request: Request):
    return JSONResponse(await run_in_threadpool(triage_execution.get_reference_c))


@_triage_model_budget
async def triage_generate_candidate_c(request: Request):
    body = await request.json()
    reproduction_result = body.get("reproduction_result") or {}
    generation = await run_in_threadpool(triage_execution.generate_candidate_patch_c, reproduction_result)
    if not generation.get("generated"):
        return JSONResponse({"generation": generation, "verification": None})
    verification = await run_in_threadpool(triage_execution.apply_and_verify_candidate_c, generation["candidate_source"])
    if verification.get("status") == "COMPILE_VERIFIED":
        triage_promotion.record_verified_candidate(
            "c", "com/example/customer/triage/TriageScenarioCService.java",
            triage_execution._BUGGY_FULL_FILE_C, generation["candidate_source"], verification.get("diff", ""))
    return JSONResponse({"generation": generation, "verification": verification})


async def triage_verify_c(request: Request):
    return JSONResponse(await run_in_threadpool(triage_execution.verify_fix_c))


async def triage_approve_c(request: Request):
    body = await request.json()
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    if not username or not password:
        return JSONResponse({"error": "admin username and password are required to approve"}, status_code=400)
    try:
        result = await run_in_threadpool(triage_execution.approve_scenario_c, username, password)
        return JSONResponse(result)
    except triage_execution.ApprovalAuthError as e:
        return JSONResponse({"error": str(e)}, status_code=401)
    except triage_execution.TriageExecutionError as e:
        return JSONResponse({"error": str(e)}, status_code=502)


async def triage_promotion_status_c(request: Request):
    summary = await run_in_threadpool(triage_promotion.get_verified_candidate_summary, "c")
    return JSONResponse(summary or {"available": False})


@owner_auth.require_owner
async def triage_promote_c(request: Request):
    """See triage_promote's docstring -- identical shape, Scenario C."""
    body = await request.json()
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    if not username or not password:
        return JSONResponse({"error": "admin username and password are required to promote"}, status_code=400)
    try:
        result = await run_in_threadpool(triage_promotion.promote_verified_candidate, "c", username, password)
        return JSONResponse(result)
    except triage_promotion.PromotionError as e:
        return JSONResponse({"error": str(e)}, status_code=409)


@owner_auth.require_owner
async def get_session_history(request: Request):
    limit = int(request.query_params.get("limit", "20"))
    before = request.query_params.get("before")
    # Default EXCLUDES workbench_mock rows (this project's own internal
    # test/demo-run mechanism) from the public recruiter-facing list --
    # real historical evidence either way, just not shown by default on
    # a page meant to represent genuine production usage. Explicit opt-in
    # only, never the public default.
    include_test_data = request.query_params.get("include_test_data") == "1"
    result = await run_in_threadpool(
        session_history.list_sessions, before_cursor=before, limit=limit, include_test_data=include_test_data)
    status_code = 400 if result.get("status") == "INVALID_CURSOR" else 200
    return JSONResponse(result, status_code=status_code)


async def get_session_detail(request: Request):
    """Owner-only (2026-12-10), with one public exception: the curated
    verified Workbench run that /api/workbench/verified-run selects, which the
    Workbench and home page link to as public evidence. Any other session id,
    or any failure to determine the verified run, is refused for a visitor."""
    session_id = request.path_params["session_id"]
    if not owner_auth.is_owner(request.headers):
        try:
            verified = await run_in_threadpool(session_history.get_latest_verified_workbench_run_id)
        except Exception:  # noqa: BLE001 - fail closed
            verified = None
        if not verified or session_id != verified:
            return owner_auth.unauthorized_response()
    detail = await run_in_threadpool(session_history.get_session_detail, session_id)
    if detail is None:
        return JSONResponse({"error": "no such session"}, status_code=404)
    return JSONResponse(detail)


@owner_auth.require_owner
async def start_dev_session_route(request: Request):
    body = await request.json()
    goal = (body.get("goal") or "").strip()
    if not goal:
        return JSONResponse({"error": "goal is required"}, status_code=400)
    rec = sessions_data.start_dev_session(
        goal, ai_assistant=body.get("ai_assistant"), model=body.get("model"))
    return JSONResponse(rec)


@owner_auth.require_owner
async def stop_dev_session_route(request: Request):
    body = await request.json()
    session_id = body.get("session_id")
    if not session_id:
        return JSONResponse({"error": "session_id is required"}, status_code=400)
    rec = sessions_data.stop_dev_session(session_id)
    status_code = 404 if "error" in rec else 200
    return JSONResponse(rec, status_code=status_code)


# --- Durable workflow (Sprint 13, BL-093) ----------------------------------
# A PARALLEL path to the Workbench run above; that path is untouched. The
# graph, the checkpoint store and the authority rules live in
# agent/durable_workflow.py; these handlers only carry HTTP in and out.
# /decide is the ONLY way a human decision enters the graph, and it is a
# plain HTTP endpoint the model has no tool for -- same shape as /decide
# on the Workbench path.
_WORKFLOW_CHECKPOINTER = None
_WORKFLOW_LOCK = threading.Lock()


def _workflow_checkpointer():
    global _WORKFLOW_CHECKPOINTER
    if _WORKFLOW_CHECKPOINTER is None:
        import workflow_checkpointer
        _WORKFLOW_CHECKPOINTER = workflow_checkpointer.PostgresWorkflowCheckpointer()
    return _WORKFLOW_CHECKPOINTER


def _workflow_guarded(fn):
    """One workflow step at a time in this process (the graph's own
    idempotency handles a duplicate that arrives after the lock is released)."""
    def run():
        if not _WORKFLOW_LOCK.acquire(timeout=0.5):
            return {"status": "busy", "reason": "another workflow step is executing"}
        try:
            return fn()
        finally:
            _WORKFLOW_LOCK.release()
    return run


@owner_auth.require_owner
async def workflow_start(request: Request):
    body = await request.json()
    requirement = (body.get("requirement") or "").strip()[:durable_workflow.MAX_REQUIREMENT_CHARS + 1]
    if not requirement:
        return JSONResponse({"error": "requirement is required"}, status_code=400)
    result = await run_in_threadpool(_workflow_guarded(
        lambda: durable_workflow.start_workflow(requirement, _workflow_checkpointer())))
    return JSONResponse(result, status_code=409 if result.get("status") == "busy" else 200)


async def workflow_describe(request: Request):
    wid = request.path_params["workflow_id"]
    result = await run_in_threadpool(lambda: durable_workflow.describe_workflow(wid, _workflow_checkpointer()))
    return JSONResponse(result, status_code=404 if result.get("status") == "not_found" else 200)


@owner_auth.require_owner
async def workflow_decide(request: Request):
    """Human approve/reject. Carries the binding hash of the exact proposal the
    human saw; the graph refuses a mismatch. Recorded as its own event type."""
    wid = request.path_params["workflow_id"]
    body = await request.json()
    decision = (body.get("decision") or "").strip().lower()
    binding = (body.get("binding") or "").strip()
    if decision not in ("approve", "reject") or len(binding) != 64:
        return JSONResponse({"error": "decision must be approve|reject and binding the 64-char proposal hash"}, status_code=400)
    await run_in_threadpool(lambda: event_ledger.record_event(
        "workflow_human_decision", source="durable_workflow", activity_class="PRODUCT_RUNTIME",
        run_id=wid, status=decision, actor_type="human", actor_role="operator",
        payload={"workflow_id": wid, "decision": decision, "binding": binding}))
    result = await run_in_threadpool(_workflow_guarded(
        lambda: durable_workflow.resume_workflow(wid, decision, binding, "human-http", _workflow_checkpointer())))
    return JSONResponse(result, status_code=409 if result.get("status") in ("busy", "refused") else 200)


@owner_auth.require_owner
async def workflow_continue(request: Request):
    """Resume after a process death. No decision is carried or accepted here;
    a workflow still waiting for approval stays waiting."""
    wid = request.path_params["workflow_id"]
    result = await run_in_threadpool(_workflow_guarded(
        lambda: durable_workflow.continue_workflow(wid, _workflow_checkpointer())))
    return JSONResponse(result, status_code=409 if result.get("status") in ("busy", "refused") else 200)


# --- JD Match (Sprint 13, BL-097) -------------------------------------------
# Public page: paste a job description, see requirement-by-requirement what
# this platform genuinely demonstrates, with clickable proof from the
# capability registry. The model proposes; agent/jd_match.py's code decides.
async def jd_match_page(request: Request):
    return FileResponse(str(WEB_DIR / "jd-match.html"))


async def jd_match_api(request: Request):
    body = await request.json()
    jd = (body.get("jd") or "")[: jd_match.MAX_JD_CHARS + 1]
    result = await run_in_threadpool(jd_match.match, jd)
    code = {"COOLDOWN": 429, "DAILY_CAP": 429, "TEMPORARILY_UNAVAILABLE": 503}.get(result.get("status"), 200)
    return JSONResponse(result, status_code=code)


async def jd_match_sample(request: Request):
    return JSONResponse({"jd": jd_match.SAMPLE_JD})


async def healthz(request: Request):
    """Liveness probe: the process is up and the event loop answers. Does no
    I/O and touches no dependency, so a slow/absent database can never make
    the cluster restart a healthy process."""
    return JSONResponse({"status": "ok"})


async def readyz(request: Request):
    """Readiness probe: the app can serve traffic. Cheap, no network I/O.
    The event ledger (Postgres) is OPTIONAL and spool-backed, so it never
    makes the pod unready; we only report whether it is configured."""
    configured = bool(os.environ.get("EVENT_LEDGER_DATABASE_URL"))
    return JSONResponse({
        "status": "ready",
        "ledger": "configured" if configured else "not_configured",
        "ledger_affects_readiness": False,
    })


routes = [
    Route("/healthz", healthz, methods=["GET"]),
    Route("/readyz", readyz, methods=["GET"]),
    Route("/api/runs", start_run, methods=["POST"]),
    Route("/api/runs/mock", start_mock_run, methods=["POST"]),
    Route("/traces/{run_id}", get_run_traces, methods=["GET"]),
    Route("/api/dashboard", get_dashboard_data, methods=["GET"]),
    Route("/api/sessions", get_sessions_data, methods=["GET"]),
    Route("/api/budget", budget_status, methods=["GET"]),
    Route("/api/gateway/keys", gateway_keys_list, methods=["GET"]),
    Route("/api/gateway/keys", gateway_keys_create, methods=["POST"]),
    Route("/api/gateway/keys/revoke", gateway_keys_revoke, methods=["POST"]),
    Route("/api/gateway/v1/call", gateway_team_call, methods=["POST"]),
    Route("/api/dev-sessions/start", start_dev_session_route, methods=["POST"]),
    Route("/api/dev-sessions/stop", stop_dev_session_route, methods=["POST"]),
    Route("/api/target-app", get_target_app, methods=["GET"]),
    Route("/api/workbench/verified-run", get_verified_workbench_run, methods=["GET"]),
    Route("/api/trainer/reset", start_demo_reset, methods=["POST"]),
    Route("/api/trainer/reset", get_demo_reset_status, methods=["GET"]),
    Route("/api/trainer/assess", assess_trainer_requirement, methods=["POST"]),
    Route("/api/trainer/catalogue", get_demo_catalogue, methods=["GET"]),
    Route("/api/trainer/runs", start_trainer_run, methods=["POST"]),
    Route("/api/runs/{run_id}", get_run, methods=["GET"]),
    Route("/api/runs/{run_id}/events", stream_events, methods=["GET"]),
    Route("/api/runs/{run_id}/decide", decide, methods=["POST"]),
    # Learn's API. Registered only when private surfaces are enabled -- see
    # PRIVATE_SURFACES_ENABLED below.
    *(
        [
            Route("/api/learn/tree", get_learn_tree_data, methods=["GET"]),
            Route("/api/learn/book.pdf", get_learn_book_pdf, methods=["GET"]),
        ]
        if PRIVATE_SURFACES_ENABLED
        else []
    ),
    Route("/api/ai-intelligence/dates", get_ai_intelligence_dates, methods=["GET"]),
    Route("/api/ai-intelligence/daily/{date}", get_ai_intelligence_day, methods=["GET"]),
    Route("/api/sessions/history", get_session_history, methods=["GET"]),
    Route("/api/sessions/history/{session_id}", get_session_detail, methods=["GET"]),
    Route("/api/showcase/{slug}", get_showcase_data, methods=["GET"]),
    Route("/api/interview-walkthrough", get_interview_walkthrough_data, methods=["GET"]),
    Route("/api/ask-codebase", ask_codebase_api, methods=["GET"]),
    Route("/api/ask-github", ask_github_api, methods=["GET"]),
    Route("/api/ai-usage/meta", ai_usage_meta, methods=["GET"]),
    Route("/api/ai-usage/sessions/{session_id}", ai_usage_session, methods=["GET"]),
    Route("/api/ai-usage/outcomes", ai_usage_record_outcome, methods=["POST"]),
    Route("/api/ai-usage/learning-records", ai_usage_record_learning, methods=["POST"]),
    Route("/api/ai-usage/{view}", ai_usage_view, methods=["GET"]),
    Route("/api/github-knowledge", github_knowledge_status, methods=["GET"]),
    *(
        [
            Route("/api/jd-match", jd_match_api, methods=["POST"]),
            Route("/api/jd-match/sample", jd_match_sample, methods=["GET"]),
        ]
        if PRIVATE_SURFACES_ENABLED
        else []
    ),
    Route("/api/workflow/start", workflow_start, methods=["POST"]),
    Route("/api/workflow/{workflow_id}", workflow_describe, methods=["GET"]),
    Route("/api/workflow/{workflow_id}/decide", workflow_decide, methods=["POST"]),
    Route("/api/workflow/{workflow_id}/continue", workflow_continue, methods=["POST"]),
    Route("/api/standing-interview/status", standing_interview_status, methods=["GET"]),
    Route("/api/standing-interview/ask", standing_interview_ask, methods=["POST"]),
    Route("/api/standing-interview/feedback", standing_interview_feedback, methods=["POST"]),
    Route("/api/triage/scenario-a/reset", triage_reset, methods=["POST"]),
    Route("/api/triage/scenario-a/reproduce", triage_reproduce, methods=["POST"]),
    Route("/api/triage/scenario-a/diagnose", triage_diagnose, methods=["POST"]),
    Route("/api/triage/scenario-a/patch", triage_patch, methods=["GET"]),
    Route("/api/triage/scenario-a/generate-candidate-patch", triage_generate_candidate, methods=["POST"]),
    Route("/api/triage/scenario-a/verify", triage_verify, methods=["POST"]),
    Route("/api/triage/scenario-a/approve", triage_approve, methods=["POST"]),
    Route("/api/triage/scenario-a/promotion-status", triage_promotion_status, methods=["GET"]),
    Route("/api/triage/scenario-a/promote", triage_promote, methods=["POST"]),
    Route("/api/triage/scenario-b/reset", triage_reset_b, methods=["POST"]),
    Route("/api/triage/scenario-b/reproduce", triage_reproduce_b, methods=["POST"]),
    Route("/api/triage/scenario-b/diagnose", triage_diagnose_b, methods=["POST"]),
    Route("/api/triage/scenario-b/reference", triage_reference_b, methods=["GET"]),
    Route("/api/triage/scenario-b/generate-candidate-patch", triage_generate_candidate_b, methods=["POST"]),
    Route("/api/triage/scenario-b/verify", triage_verify_b, methods=["POST"]),
    Route("/api/triage/scenario-b/approve", triage_approve_b, methods=["POST"]),
    Route("/api/triage/scenario-b/promotion-status", triage_promotion_status_b, methods=["GET"]),
    Route("/api/triage/scenario-b/promote", triage_promote_b, methods=["POST"]),
    Route("/api/triage/scenario-c/reset", triage_reset_c, methods=["POST"]),
    Route("/api/triage/scenario-c/reproduce", triage_reproduce_c, methods=["POST"]),
    Route("/api/triage/scenario-c/diagnose", triage_diagnose_c, methods=["POST"]),
    Route("/api/triage/scenario-c/reference", triage_reference_c, methods=["GET"]),
    Route("/api/triage/scenario-c/generate-candidate-patch", triage_generate_candidate_c, methods=["POST"]),
    Route("/api/triage/scenario-c/verify", triage_verify_c, methods=["POST"]),
    Route("/api/triage/scenario-c/approve", triage_approve_c, methods=["POST"]),
    Route("/api/triage/scenario-c/promotion-status", triage_promotion_status_c, methods=["GET"]),
    Route("/api/triage/scenario-c/promote", triage_promote_c, methods=["POST"]),
    # Five public surfaces (see docs/COMPANY_VISION.md's public product
    # structure decision). "/" and "/workbench" both serve the same public
    # preview page — Workbench is the flagship/default landing surface.
    Route("/", home_page, methods=["GET"]),
    Route("/case-study/durable-agent", case_study_durable_agent_page, methods=["GET"]),
    Route("/workbench", workbench_page, methods=["GET"]),
    Route("/dashboard", dashboard_page, methods=["GET"]),
    Route("/usage", usage_page, methods=["GET"]),
    Route("/usage/session/{session_id}", usage_page, methods=["GET"]),
    Route("/showcase/{slug}", showcase_page, methods=["GET"]),
    Route("/ask-codebase", ask_codebase_page, methods=["GET"]),
    Route("/ask-codebase/examples", ask_codebase_examples_page, methods=["GET"]),
    Route("/eval", eval_page, methods=["GET"]),
    Route("/recruiters", recruiters_page, methods=["GET"]),
    Route("/interviewer", interviewer_page, methods=["GET"]),
    Route("/kraken", kraken_page, methods=["GET"]),
    Route("/how-i-build", how_i_build_page, methods=["GET"]),
    Route("/ai-radar", ai_radar_page, methods=["GET"]),
    Route("/build-story", build_story_page, methods=["GET"]),
    Route("/api/ai-radar", ai_radar_api, methods=["GET"]),
    Route("/ai-usage", ai_usage_page, methods=["GET"]),
    Route("/applications", applications_page, methods=["GET"]),
    Route("/applications.json", applications_json, methods=["GET"]),
    Route("/applications_pdf/{name}", applications_pdf, methods=["GET"]),
    Route("/applications/approve", applications_approve, methods=["POST"]),
    Route("/applications/queue", applications_queue, methods=["GET"]),
    Route("/applications/queue/update", applications_queue_update, methods=["POST"]),
    Route("/standing-interview", standing_interview_page, methods=["GET"]),
    Route("/triage", triage_page, methods=["GET"]),
    Route("/triage/scenario-b", triage_page_b, methods=["GET"]),
    Route("/triage/scenario-c", triage_page_c, methods=["GET"]),
    Route("/triage/evidence", triage_evidence_page, methods=["GET"]),
    # Learn and JD Match: PUBLIC routes removed in Sprint 14 (Owner decision).
    # They are personal/internal tools, not part of the recruiter-facing
    # deployment. Nothing was deleted -- the implementations, datasets and
    # tests are untouched, and setting PRIVATE_SURFACES_ENABLED restores them
    # for local/authenticated use. In production the env var is absent, so
    # /learn, /learn/*, /jd-match and their APIs fall through to a real 404.
    *(
        [
            Route("/jd-match", jd_match_page, methods=["GET"]),
            Route("/learn", learn_page, methods=["GET"]),
            Route("/learn/{path:path}", learn_page, methods=["GET"]),
        ]
        if PRIVATE_SURFACES_ENABLED
        else []
    ),
    # Retired public terminology — kept as redirects, not dead links.
    Route("/trainer", redirect_trainer_to_workbench, methods=["GET"]),
    Route("/sessions", redirect_sessions_to_usage, methods=["GET"]),
    # Internal/debug tool — deliberately not in public navigation.
    Route("/control-plane", control_plane_page, methods=["GET"]),
    # These shadow the static mount below. Without them, StaticFiles serves
    # /learn.html and /jd-match.html verbatim even though /learn and /jd-match
    # are unregistered -- a real leak found on 2026-09-29 by probing the mount
    # directly. Keep this block immediately above the Mount: routes match in
    # order, and moving the Mount above it would silently re-open the hole.
    *(
        []
        if PRIVATE_SURFACES_ENABLED
        else [
            Route("/learn.html", private_surface_not_found, methods=["GET"]),
            Route("/jd-match.html", private_surface_not_found, methods=["GET"]),
            Route("/learn.js", private_surface_not_found, methods=["GET"]),
            Route("/learn.css", private_surface_not_found, methods=["GET"]),
            Route("/jd-match.js", private_surface_not_found, methods=["GET"]),
            Route("/jd-match.css", private_surface_not_found, methods=["GET"]),
            Route("/learn-data.json", private_surface_not_found, methods=["GET"]),
            Route("/learn-tree.json", private_surface_not_found, methods=["GET"]),
            Route("/learn-deep-topics.json", private_surface_not_found, methods=["GET"]),
        ]
    ),
    # Applications Review static filenames must not bypass the ?k= gate.
    # /applications, /applications.json and /applications_pdf/{name} are
    # handled above; these catch raw static fall-through.
    Route("/applications.html", private_surface_not_found, methods=["GET"]),
    Mount("/", app=StaticFiles(directory=str(WEB_DIR), html=True), name="static"),
]


class ForceRevalidateStaticAssets(BaseHTTPMiddleware):
    """REAL PRODUCTION DEFECT (found 2026-09-18 while investigating an
    Owner-reported 'no UI changes visible' screenshot): neither
    StaticFiles's mount nor the individual page routes' FileResponse calls
    set a Cache-Control header, so a static .js/.css/.html response is
    served with only ETag/Last-Modified -- with no explicit freshness
    lifetime, browsers fall back to HEURISTIC caching and can keep serving
    an old cached script for hours after a real deploy, with zero error or
    visual indication. Reproduced directly (not assumed): after this
    session's usage.js chart commit was already live and byte-identical on
    the server (confirmed via diff against a fresh curl), a real
    Chrome tab's rendered Usage page still had zero <svg> chart elements;
    only feeding the freshly no-store-fetched script back through eval()
    made the chart appear -- proving the RUNNING script in that tab was a
    stale cached copy, not a missing feature. `no-cache` (not `no-store`)
    is the correct fix: it forces a conditional GET against the existing
    ETag on every load (a fast 304 when unchanged, real content
    immediately after a deploy), rather than disabling caching's benefit
    entirely."""

    async def dispatch(self, request, call_next):
        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "no-cache")
        return response


# All assets are first-party (fonts self-hosted at /fonts/fonts.css). 'unsafe-inline'
# is needed only because several pages carry an inline <style> block and
# standing-interview.html one inline <script>; no 'unsafe-eval'.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline'; "
    "style-src 'self' 'unsafe-inline'; "
    "font-src 'self'; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
}


class SecurityHeaders(BaseHTTPMiddleware):
    """Adds baseline security headers to every response. setdefault, so a more
    specific route can override one deliberately."""

    async def dispatch(self, request, call_next):
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response


app = Starlette(
    routes=routes,
    middleware=[Middleware(ForceRevalidateStaticAssets), Middleware(SecurityHeaders)],
)


if __name__ == "__main__":
    API_KEY = get_api_key()  # fails fast here, not mid-request, if missing
    # Same infra-only pattern already used for the Customer app
    # (server.port=${PORT:8080}, see docs/DECISIONS.md): Railway assigns
    # a dynamic PORT and requires binding 0.0.0.0, not 127.0.0.1. Local
    # dev (no PORT set) keeps the exact previous behavior — loopback
    # only, port 8420 — so this never changes local-laptop usage.
    port = int(os.environ.get("PORT", "8420"))
    host = "0.0.0.0" if "PORT" in os.environ else "127.0.0.1"
    if os.environ.get("GITHUB_KNOWLEDGE_SYNC") == "1":
        _ensure_github_sync()   # production: warm the GitHub index at boot
    print(f"Agentic Software Delivery: http://{host}:{port} (Workbench/Dashboard/Usage/Learn)", file=sys.stderr)
    uvicorn.run(app, host=host, port=port)
