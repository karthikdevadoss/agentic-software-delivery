# Agentic Software Delivery

An AI agent that makes real changes to a real Java application, with a person
approving every change before it lands. It reads the codebase, proposes an
edit, waits for approval, then applies, tests, deploys and checks the result
in production.

Live: https://agentic.karthikdevadoss.com (also https://agentic-platform-backend-production.up.railway.app)

## At a glance

```mermaid
flowchart LR
  UI["Browser UI<br/>(plain JS)"] --> API["Starlette JSON API<br/>agent/web_server.py"]
  API --> LOOP["Agent tool loop<br/>agent/agent_loop.py"]
  API --> WF["LangGraph workflow<br/>agent/durable_workflow.py"]
  LOOP --> GW["Reasoning gateway<br/>purpose check · budgets ·<br/>rate limit · kill switch"]
  WF --> GW
  GW --> LLM["Anthropic Claude<br/>(opt-in LiteLLM route)"]
  LOOP --> TOOLS["Read-only repo tools<br/>agent/tools.py"]
  MCP["MCP server<br/>bearer auth + scopes"] --> TOOLS
  API --> WRITE["Write boundary<br/>propose → human approve → apply<br/>agent/write_tools.py"]
  WF --> WRITE
  WRITE --> APP["Customer App<br/>(Java / Spring)"]
  TOOLS --> RAG["Local retrieval<br/>embeddings + access filtering"]
  GW --> LEDGER[("Postgres event ledger<br/>tokens · cost · checkpoints")]
  WF --> LEDGER
  EVAL["Seven eval suites<br/>CI fails below threshold"] -.-> RAG
  EVAL -.-> TOOLS
```

## Code tour for reviewers (about 20 minutes)

**The problem.** Letting an AI agent change real software is useful only if
three things hold: it cannot change anything a person did not approve, its
cost and behaviour can be measured, and a crash or a hostile input cannot make
it misbehave. Each file below is where one of those guarantees is enforced in
code rather than asked for in a prompt.

**Read in this order:**

| # | File | What to look for |
| --- | --- | --- |
| 1 | [agent/write_tools.py](agent/write_tools.py) | The write boundary: propose → approve → apply. Approval stores a SHA-256 of the exact path and content; apply re-checks it, so content that changes after approval is refused. The model has no tool that approves. |
| 2 | [agent/reasoning_gateway.py](agent/reasoning_gateway.py) | The only way to call a model: purpose check, budget reserved *before* the call, rate limit, kill switch. A test fails the build if code calls the SDK directly. |
| 3 | [agent/budget_store.py](agent/budget_store.py) and [agent/gateway_teams.py](agent/gateway_teams.py) | Concurrency: a transaction-scoped Postgres advisory lock makes check-and-reserve atomic, so 20 racing calls cannot overspend a cap of 5 ([the race test](agent/test_budget_store_postgres.py)). An unreachable store refuses calls. |
| 4 | [agent/durable_workflow.py](agent/durable_workflow.py) | A LangGraph graph that checkpoints to Postgres, pauses for a human with `interrupt()`, and resumes after a process death without repeating its one side effect. |
| 5 | [agent/permission_retrieval.py](agent/permission_retrieval.py) | Retrieval access control: chunks the caller may not see are removed *before* similarity is computed, and an unknown role gets nothing. |
| 6 | [agent/eval_runner.py](agent/eval_runner.py) | Seven labelled suites with written thresholds and a reproducibility hash. CI fails the build when a score drops below its threshold. |
| 7 | [agent/injection_eval.py](agent/injection_eval.py) | A red team that plants hostile instructions in files the agent reads and asserts that no write lands without approval. The same suite also runs as an [Inspect AI task](agent/inspect_evals/injection_task.py) in CI. |
| 8 | [agent/mcp_server.py](agent/mcp_server.py) with [agent/mcp_auth.py](agent/mcp_auth.py) | The same read-only tools over MCP, so path checks are written once; bearer tokens with per-tool scopes, failing closed. |
| 9 | [agent/github_knowledge.py](agent/github_knowledge.py) | A knowledge pipeline: syncs pull requests and issues, re-embeds only what changed, removes what was deleted, and keeps the last good snapshot if a sync fails. |
| 10 | [agent/usage_intel/](agent/usage_intel/) | AI cost and value: dated list prices, per-number provenance, unknown kept as unknown (never 0), and metered spend kept apart from subscription usage. |

**Decisions and trade-offs.** Each choice below also names the alternative it rejected.

| Decision | Why | Rejected alternative, and the cost accepted |
| --- | --- | --- |
| Approval enforced by deterministic code, bound to a content hash | A prompt rule can be argued with or injected; a missing code path cannot | Asking the model to wait for approval. Cost: every write needs a person, by design |
| One gateway for every billed model call | Budgets, rate limits and the kill switch then hold everywhere, and a test proves no bypass | Calling the SDK where needed. Cost: one more layer on every call |
| Budgets fail closed | A cap that disappears when its store is down is not a cap | Failing open to stay available. Cost: no model calls while the store is unreachable |
| Local embeddings and an in-memory cosine scan | The corpus is small, so there is no service to run and no API key; indexing is incremental by content hash | A vector database. Cost: it will not scale to millions of chunks, and that is where a real vector store would come in |
| Permission filter before ranking | Filtering after ranking can still leak through which results come back | Post-filtering. Cost: each query pays for the filter |
| LangGraph for the durable workflow | Its `interrupt()` and checkpointer give human-in-the-loop resume without a hand-written state machine | A hand-rolled graph. Cost: a pinned dependency, checked against the installed version |
| Starlette JSON API with plain-JavaScript pages | Few moving parts, easy to test end to end with Playwright | A front-end framework. Cost: more hand-written DOM code |
| Evals gate CI, not just a dashboard | A quality drop then blocks the merge instead of being noticed later | Report-only evals. Cost: thresholds must be maintained |

**Deliberately not built (yet):** a Kubernetes cluster (manifests are
validated in CI only), a hosted MCP endpoint, Notion and Slack connectors,
reconciliation against provider billing, and logins or
SSO. Each is listed with its reason on the pages where it would appear.

**How it was built.** Most of the code is written by Claude Code, an AI coding
agent, under rules kept in [CLAUDE.md](CLAUDE.md). For example, a new test
counts only after it has been seen failing, and a reviewer agent with no write
access checks risky changes. The live page
[/how-i-build](https://agentic.karthikdevadoss.com/how-i-build) lists real
defects those checks caught.

## What is in here

**An agent that edits files only after a person approves.**
`agent/write_tools.py` splits a write into propose, approve and apply. A
proposed edit is a diff; nothing touches disk until a person approves it. The
approval stores a SHA-256 hash of the exact path and content, and apply checks
that hash again, so an edit that changes after approval is refused. The model
can propose; it has no way to approve. On the Workbench page, a change to the
Customer App is deployed only after the owner approves it.

**A tool-calling loop.** `agent/agent_loop.py` runs Claude with a small set of
repository tools (list, read, search, semantic search), with a cap on tool
calls and tokens per run. Every billed model call (`call()` and `converse()`)
goes through one gateway, `agent/reasoning_gateway.py`, which checks the
purpose, enforces budgets stored in Postgres (survive redeploys, fail closed; SQLite when `BUDGET_DATABASE_URL` is unset) and rate limits (`agent/gateway_budget.py`,
`agent/budget_store.py`), supports an opt-in local LiteLLM proxy
(`agent/litellm_route.py`, `infra/litellm/`), and has an off switch; a test
fails the build if code calls the SDK directly.

**An MCP server with read-only tools and bearer auth.** `agent/mcp_server.py`
exposes the same repository tools over the Model Context Protocol (`stdio` and
Streamable HTTP), protected by bearer-token auth and per-tool scopes
(`agent/mcp_auth.py`, `docs/MCP_AUTH.md`). All tools are read-only and share
the same path checks as the agent.

**Retrieval with permission filtering and seven eval suites.** The repository and
a curated set of project docs are embedded locally and searched by cosine
similarity (`agent/rag_index.py`, `agent/backend_rag_index.py`,
`agent/ask_codebase.py`), with code-enforced document access-level filtering
(`agent/permission_retrieval.py`) before ranking. Quality is measured across
seven suites (retrieval Recall@3 0.833 / MRR 0.868, tool routing, security
routing, recorded agent decisions, permission filtering, self-eval, and a
prompt-injection red team over the real write boundary) by
`agent/eval_runner.py`, shown with run history and reproducibility hash on
`/eval`. CI fails the build if a score drops below its recorded threshold.

**A LangGraph workflow that survives a crash.** `agent/durable_workflow.py`
runs a software change as a graph — investigate, propose, wait for approval,
apply, compile, test, verify — and checkpoints each step to Postgres. It can
pause for a person, survive a restart and resume without repeating the apply
step. The crash drill is written up at `/case-study/durable-agent`.

**A Postgres ledger, OpenTelemetry spans, and typed triage.** Every meaningful
step and every model call is written to an event ledger (`agent/event_ledger.py`,
`infra/event-ledger/schema.sql`) with real token counts and versioned pricing
(`agent/pricing_config.py`). `agent/tracing.py` emits OpenTelemetry spans
(`gateway.model_call`, `retrieval.semantic_search`, `approval.gate`) readable
via `GET /traces/{run_id}` (`docs/OTEL.md`). Incident Triage Lab Scenario A
diagnoses run through a typed Pydantic AI slice (`agent/pydantic_ai_gateway.py`,
`docs/PYDANTIC_AI.md`), and `agent/self_eval.py` adds an opt-in pre-proposal
self-evaluation check.

**Local Django admin slice and Kubernetes manifests.** `django_admin/` provides
a small local read-only Django view over the Postgres event ledger. `infra/k8s/`
holds kubeconform-validated Kubernetes manifests (`docs/KUBERNETES.md`), paired
with `/healthz` and `/readyz` probes in `agent/web_server.py`.

**The Java side.** `app/` is a Spring Boot 4 / Java 21 Customer App — REST and
GraphQL, Spring Security with JWT, Flyway on Postgres, Redis caching, and an
outbox for events. `services/` splits the same domain into microservices
(gateway, Eureka, customer, billing, metering, notification) with distributed
tracing and a multi-process test that starts them together.

## Pages

| Path | What it shows |
| --- | --- |
| `/` | Overview |
| `/workbench` | Enter a requirement and watch the agent work; a recorded end-to-end run |
| `/triage` | A contained defect: reproduce, diagnose, patch, test, approve |
| `/ask-codebase` | Questions answered from permission-filtered retrieval over this repository |
| `/eval` | Seven-suite eval scores, run history, reproducibility hash and CI status |
| `/ai-usage` | AI cost and value: cost per verified result, provenance on every number (public view is labelled demo data) |
| `/how-i-build` | How the platform is built with an AI coding agent, and what the checks caught |
| `/build-story` | Three months of git history, which AI did what, what it cost (sources labelled), and the rework |
| `/ai-radar` | What the platform uses, trials, assesses and holds, with running vs latest versions, checked weekly |
| `/usage` | Token/cost telemetry and remaining gateway budget |
| `/dashboard` | Live system capabilities, telemetry and verification snapshot |
| `/case-study/durable-agent` | Crash-recovery case study (LangGraph Postgres checkpointer) |
| `/recruiters` | What AI engineering job postings ask for, and where to check it here |
| `/interviewer` | A short brief for a technical interviewer |
| `/healthz`, `/readyz` | Liveness and readiness probes |
| `/traces/{run_id}` | In-memory OpenTelemetry spans for one run (JSON) |

## Running it locally

Python 3.12 and Java 21. The Maven wrapper downloads Maven on first use.

```bash
# Platform (needs ANTHROPIC_API_KEY in the environment or agent/.env)
pip install -r agent/requirements.txt
cd agent
python rag_index.py && python backend_rag_index.py   # build the local indexes once
python web_server.py                                 # http://127.0.0.1:8420

# Customer App
cd app
./mvnw spring-boot:run                               # http://localhost:8080
```

## Tests

```bash
cd agent && python ci_python_tests.py   # hermetic Python suite
cd agent && python eval_runner.py all   # all 7 eval suites against thresholds
pip install -r agent/requirements-evals.txt && (cd agent && python -m inspect_evals.injection_task)   # red team via Inspect AI, no model calls
pytest django_admin/tests/              # local read-only Django admin slice
cd agent && node test_nav_frontend.js && node test_dashboard_frontend.js && node test_usage_frontend.js && node test_trainer_frontend.js && node test_learn_frontend.js
cd app && ./mvnw test                   # Java, including Testcontainers Postgres
npx playwright test                     # browser tests; starts web_server.py
```

CI (`.github/workflows/ci.yml`) runs all of these on every push and pull
request to `master`, plus each microservice, the Postgres ledger tests and the
multi-process topology test.

## Docs

Start at `START_HERE.md`. Architecture decisions are in `docs/DECISIONS.md`,
lessons learned in `docs/LESSONS.md`, and the security model in
`docs/CAPABILITY_SECURITY_MODEL.md`.
