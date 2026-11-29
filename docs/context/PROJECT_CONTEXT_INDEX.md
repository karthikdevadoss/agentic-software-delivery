# Project Context Index and Platform Map

The model-neutral entry point to this repository. Any AI partner (Claude,
ChatGPT, Grok, Gemini) or person can read this one file to learn what the
platform is, what each part does and why, where the code and tests are,
what is live, and what is not built. It points to detail rather than copying
it; when this file and a linked source disagree, the source wins and this
file must be corrected.

**Freshness is checked by CI.** `scripts/platform_map_check.py` fails the
build when a page or API family in `agent/web_server.py`, or a package under
`agent/`, is not mentioned here, or when a file path written here no longer
exists. Updating this file is part of finishing any change that adds,
removes or materially changes a capability (CLAUDE.md, "Durable-state
rules").

Last reviewed: 2026-11-29.

## 1. What the platform is, in one paragraph

A live AI agent platform (https://agentic.karthikdevadoss.com) that does
real engineering work on a real Java application, the Customer App, and
proves each step. The agent investigates a repository, proposes a change,
waits for a person to approve that exact change, then applies, tests,
deploys and verifies it. Around that core sit the parts any company needs to
let many teams use AI safely: one model gateway with budgets, retrieval that
respects permissions, evaluations that gate CI, tracing, and cost
accounting. Most of the code was written by Claude Code under the owner's
direction and rules (see `CLAUDE.md` and https://agentic.karthikdevadoss.com/how-i-build).
The platform's abilities are not the same thing as the owner's personal
abilities; this file describes the platform.

## 2. How the parts fit together

```
visitor / owner
   |  HTTPS
   v
Starlette web server (agent/web_server.py)  -- serves pages in agent/web/
   |
   +-- Workbench / durable workflow -----> write boundary (propose -> approve -> apply)
   |                                          |
   |                                          v
   |                                    Customer App repo (app/), tests, Railway deploy
   |
   +-- Ask the Codebase / Standing Interview --> permission filter -> local embeddings -> ranked chunks
   |
   +-- every billed model call --> reasoning gateway --> budget store (Postgres, locked) --> Anthropic API
   |                                  (purpose, team, kill switch, rate limit)
   |
   +-- event ledger (Postgres) <-- runs, costs, outcomes;  OpenTelemetry spans -> trace viewer
```

Request flow for one Workbench change: requirement -> acceptance contract ->
agent investigates with read-only tools -> proposes a diff -> a person
approves (a SHA-256 of the exact path and content is stored) -> apply
re-checks the hash -> compile and test -> commit -> deploy -> independent
check that the requested effect is live -> outcome recorded in the ledger.

## 3. Capability map

Each row: what it is, the problem it solves, words to know, where the code
and tests are, and what is live.

### Core: changing software safely

| Capability | What and why | Vocabulary | Code | Tests / evidence | Live |
|---|---|---|---|---|---|
| Write boundary | An AI may propose edits but only a person can approve them; approval is bound to a content hash so a changed edit is refused. Solves "an agent changed something nobody approved". | human-in-the-loop (HITL), approval, content hash, SHA-256 | `agent/write_tools.py` | `agent/test_write_tools.py`, `agent/injection_eval.py` | used by `/workbench` |
| Workbench | The agent takes a requirement for the Customer App through investigate, propose, approve, apply, test, deploy, verify. | agent, tool calling, acceptance contract, verification | `agent/agent_loop.py`, `agent/execution_agent.py`, `agent/demo_execution.py`, `agent/acceptance_contract.py`, `agent/verify_change.py` | featured run `trainer-77253c05` (`/api/workbench/verified-run`) | `/workbench` (`/trainer` redirects), `/api/trainer`, `/api/runs`, `/api/target-app` |
| Durable workflow | A LangGraph graph that saves its state to Postgres, pauses for a person with `interrupt()`, and resumes after a crash without repeating its side effect. Solves "a long agent task dies halfway". | orchestration, workflow state, checkpoint, idempotency, durable execution | `agent/durable_workflow.py`, `agent/workflow_checkpointer.py` | `agent/test_durable_workflow.py`, case study | `/api/workflow`, `/case-study/durable-agent` |
| Customer App | The real target application the agent changes: Java 21, Spring Boot, REST and GraphQL, Postgres, Kafka, plus six microservices. | backend, ORM (Hibernate/JPA), microservices, outbox | `app/`, `services/` | Maven tests in CI, Testcontainers | deployed on Railway |
| Incident Triage Lab | Three real past defects of the Customer App, replayed: reproduce, AI diagnosis, candidate patch, approval, verify, promote. | root cause, reproduction, regression test | `agent/triage_execution.py`, `agent/triage_promotion.py`, `triage/scenarios.yaml` | `agent/web/triage-evidence.json` (Java 18 of 20 passed, 2 need Docker) | `/triage`, `/triage/evidence`, `/api/triage` |

### Access and governance: one gateway for model calls

| Capability | What and why | Vocabulary | Code | Tests / evidence | Live |
|---|---|---|---|---|---|
| Reasoning gateway | The only path to a model. Checks the declared purpose, reserves budget before the call, enforces rate limits and a kill switch. A test fails the build if code calls the SDK directly. | model gateway, kill switch, rate limit, fail closed | `agent/reasoning_gateway.py`, `agent/pydantic_ai_gateway.py`, `agent/litellm_route.py`, `infra/litellm/` | `agent/test_reasoning_gateway.py` and related | used by every billed feature |
| Budgets | Spend caps reserved in a locked Postgres transaction, so racing calls cannot overspend; an unreachable store refuses calls. | concurrency, advisory lock, race condition, worst-case reservation | `agent/budget_store.py`, `agent/gateway_budget.py`, `agent/triage_budget.py`, `agent/si_budget.py` | `agent/test_budget_store_postgres.py` (20 racing calls, cap 5, exactly 5 pass) | `/api/budget` |
| Per-team keys and budgets | Each team has its own daily cap, rate limit, allowed models and allowed purposes, inside the platform ceiling. Keys are stored only as SHA-256 hashes. No outside team uses them yet. | multi-tenancy, API key, least privilege, quota | `agent/gateway_teams.py`, `agent/gateway_teams.json` | `agent/test_gateway_teams.py` | `/api/gateway` (owner creates keys; calls need a key) |
| Owner authentication | Owner-only actions require a token held in Railway, never in the repo. | authentication, authorization, bearer token | `agent/owner_auth.py` | `agent/test_owner_auth_and_triage_budget.py` | owner-only routes |
| MCP server | The same read-only repository tools exposed over the Model Context Protocol, with per-tool scopes on bearer tokens. Runs locally; not hosted on the public site. | MCP, tool, scope, bearer auth | `agent/mcp_server.py`, `agent/mcp_auth.py` | `agent/test_mcp_server.py` | local only |

### Context: grounding answers in trusted knowledge

| Capability | What and why | Vocabulary | Code | Tests / evidence | Live |
|---|---|---|---|---|---|
| Ask the Codebase | Questions answered from the real repository with sources. Chunks the caller may not see are removed before ranking. | RAG, embedding, semantic search, chunk, permission-aware retrieval | `agent/ask_codebase.py`, `agent/permission_retrieval.py`, `agent/embeddings.py` (local `BAAI/bge-small-en-v1.5`), `agent/rag_index.py`, `agent/backend_rag_index.py` | eval suites "Retrieval" and "Permission-aware retrieval (zero leaks)" | `/ask-codebase`, `/api/ask-codebase` |
| GitHub knowledge pipeline | Syncs pull requests and issues every 30 minutes, re-embeds only what changed, removes what was deleted, keeps the last good snapshot if a sync fails. | knowledge pipeline, incremental indexing, freshness | `agent/github_knowledge.py`, `agent/knowledge/` | `agent/test_github_knowledge.py` | `/api/ask-github`, `/api/github-knowledge` |
| Standing Interview | An AI assistant that answers questions about the owner's career from a private corpus (not in this repo). Labelled "an AI assistant, not me". | grounding, corpus, citation | `agent/standing_interview.py`, `agent/si_quality.py`, `agent/si_acceptance.py` | acceptance check pending before round 2 | `/standing-interview`, `/api/standing-interview` |

### Quality, observability and cost

| Capability | What and why | Vocabulary | Code | Tests / evidence | Live |
|---|---|---|---|---|---|
| Evaluations | Seven labelled suites with thresholds that fail CI when a score drops: Retrieval, Tool routing, Security routing, Agent decisions, Permission-aware retrieval, Agent self-evaluation, Prompt-injection red team. | eval, threshold, red team, prompt injection, reproducibility | `agent/eval_runner.py`, `agent/injection_eval.py`, `agent/evals/`, `agent/inspect_evals/` (Inspect AI) | `agent/web/eval-results.json` | `/eval` |
| Tracing | Each Ask the Codebase answer gets a trace id; spans show permission filter, embedding and ranking times. The question text is not stored. | observability, OpenTelemetry, span, trace | `agent/tracing.py` | trace tests | `/traces` |
| Event ledger | Postgres record of runs, model calls, costs and outcomes, with versioned prices. | ledger, provenance, audit trail | `agent/event_ledger.py`, `agent/pricing_config.py`, `infra/event-ledger/` | event ledger CI job (real Postgres) | `/api/dashboard`, `/dashboard` |
| AI Usage and value | Cost per verified result, metered spend kept apart from subscription usage, unknown kept as unknown. Visitors see labelled demo data. | cost attribution, token economics, unit cost | `agent/usage_intel/`, `agent/claude_code_hook.py`, `agent/session_history.py` | usage_intel tests | `/ai-usage`, `/api/ai-usage`, `/usage` (`/sessions` redirects), `/api/sessions`, `/api/dev-sessions` |
| AI radar | A weekly zero-cost check of AI tools and models against what the platform uses; daily notes when published. | technology radar | `agent/ai_radar/`, `agent/ai_intelligence.py` | `scripts/ai_radar_check.py` | `/ai-radar`, `/api/ai-radar`, `/api/ai-intelligence` |

### Pages for reviewers and the owner

| Page | Purpose | Code | Access |
|---|---|---|---|
| Home `/` | Overview and tour | `agent/web/home.html` | public |
| `/kraken` | Maps the platform to the Kraken AI Foundations posting, with honest gaps | `agent/web/kraken.html` | public, unlisted |
| `/recruiters`, `/interviewer` | Requirement-by-requirement evidence for 13 postings (from 6 Oct 2026); interviewer brief | `agent/publish_recruiters_page.py`, `agent/web/recruiters.html` | public |
| `/how-i-build`, `/build-story` | How Claude Code builds under rules; week-by-week history and cost | `agent/build_story/`, `scripts/build_story_data.py` | public |
| `/showcase`, `/api/showcase`, `/api/interview-walkthrough` | Job-specific showcase renderer | `agent/showcase_data.py`, `agent/interview_walkthrough_data.py` | direct URL only |
| `/control-plane` | Internal approval/debug tool | `agent/web/control-plane.html` | owner only |
| `/applications`, `/applications_pdf` | Owner's job application review queue | `agent/applications_apply_queue.py`, `agent/publish_applications_review.py` | owner key only |
| `/jd-match`, `/api/jd-match`, `/learn`, `/api/learn` | Private tools (JD matching, learning tree) | `agent/jd_match.py`, `agent/learn_tree.py` | off in production |
| `/healthz`, `/readyz` | Health checks; `scripts/live_check.py` checks the live site | `agent/web_server.py` | public |

Support folders: `agent/demo_baseline/` (the page "Reset demo" restores),
`agent/fixtures/` (test inputs, including the captured Kraken posting).

## 4. Not built, or limited (stated so nobody overclaims)

- No Kubernetes cluster: manifests in `infra/k8s/` are validated in CI only.
- MCP server is not hosted publicly. No Notion or Slack connectors.
- Per-team keys exist; no outside team uses them.
- No reconciliation against provider billing; no logins or SSO for visitors.
- AWS Bedrock and Ragas not used. Inspect AI runs one suite; six run on the own harness.
- Django: only a small read-only admin over the event ledger, run locally (`django_admin/`).
- Local embeddings with an in-memory scan: fine for this corpus, not for millions of chunks.

## 5. Where to go deeper

| Question | File |
|---|---|
| Startup sequence and current engineering state | `START_HERE.md`, then `python agent/state_brief.py` (needs code execution); without execution read `docs/PROJECT_STATUS.md` |
| Reviewer's code tour, decisions and trade-offs | `README.md` ("Code tour for reviewers") |
| Architecture decisions and why | `docs/DECISIONS.md` |
| Reusable technical lessons | `docs/LESSONS.md` |
| Interview-style deep dives per topic | `docs/interview-scenarios/` |
| Kraken preparation state | `docs/KRAKEN_PREP_HANDOFF.md` |
| Rules for AI agents | `AGENTS.md`, `CLAUDE.md` |
| Purpose, principles, collaboration (September 2026 originals) | `docs/context/PROJECT_PURPOSE_AND_GOALS.md`, `docs/context/OWNER_ENGINEERING_PRINCIPLES.md`, `docs/context/MODEL_COLLABORATION_PROTOCOL.md` |

The owner's private context (goals, learning progress, roles, preferences)
lives in the private repository `karthikdevadoss/karthik-ai-context`, starting
at `current/SESSION_ROUTER.md`. Nothing private is copied here.
