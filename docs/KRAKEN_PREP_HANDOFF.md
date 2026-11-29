# Kraken interview prep: handoff

Owner goal: get the Kraken **Senior Software Engineer – AI Foundations** job
(Berlin, hybrid). Recruiter call with Brad on **3 Dec 2026**. This file is the
pick-up point for any agent (Claude, Grok bot, a person) continuing this work.
Read it, then `START_HERE.md`.

## Rules that must not be broken

- **Freeze the live site on 2 Dec 2026.** No deploys from then until after the interview.
- **Deploy the platform only with** `./scripts/deploy_platform_with_si_corpus.sh`,
  never plain `railway up`. That ships without the Standing Interview knowledge
  base, and the page silently stops answering (this happened on 25 Nov).
- The corpus `agent/.si_corpus/corpus.json` is built from the **private**
  `karthik-ai-context` repo by `scripts/build_si_corpus.py`. **Never commit it.**
  This repo is public. It must be untracked but not gitignored, so `railway up`
  uploads it.
- After every deploy run `python scripts/live_check.py`. It must print PASS for
  both addresses. It makes no model calls.
- The owner has said: **no model-cost tests** and use tokens efficiently. The
  deploy's model quality gate has been skipped with `SKIP_MODEL_GATE=1`, with
  owner approval each time. Do not run model-calling evals without asking.
- Any page claim about the owner's career must match the submitted CV. Headline:
  "Senior AI Platform Engineer" on the submitted CV (historical); public pages use the owner-approved
  positioning of 2026-11-29: "Software Engineer · Enterprise backend (Java, Spring Boot, AWS) · Applied AI".
  Never invent salary, titles or years.

## Done (26 Nov 2026), all merged and live

| PR | What |
|---|---|
| #65 | `scripts/live_check.py` + daily "Live check" GitHub Action; deploy rule in START_HERE; honest budget wording ("reset on redeploy"); CV headline; Standing Interview corpus redeployed (361 chunks) |
| #66 | Unlisted `/kraken` page: four AI Foundations areas + three squads, verbatim posting quotes (tested against `agent/fixtures/kraken_ai_foundations_posting_2026-11-26.txt`), honest gaps |
| #67 | "Evals" in the public nav; Standing Interview labelled "This is an AI assistant, not me"; eval snapshot republished from a clean tree (same scores) |
| #68 | README "At a glance" architecture diagram |
| #69 | "Try it in 60 seconds" tour at the top of `/kraken`; `/ask-codebase?q=...` deep link; this handoff doc |
| #73 | Gateway/Triage/Standing Interview budgets in Postgres (survive redeploys, fail closed) |
| #74 | GitHub knowledge pipeline (`agent/github_knowledge.py`): PRs/issues synced every 30 min, re-embeds only changed items, removes deleted ones, freshness on every hit, keep-last-good + committed snapshot (`agent/knowledge/github_snapshot.json`). Panel on Ask the Codebase; `/api/ask-github`, `/api/github-knowledge`. Railway: `GITHUB_KNOWLEDGE_SYNC=1` |
| #75 | Trace viewer: every Ask the Codebase answer returns a `trace_id`; `/traces/{id}` waterfall (`ask_codebase.request` → `permission.filter`, `embedding.query`, `retrieval.rank`). Question never recorded as text |
| #71 | 43-second captioned walkthrough video on `/kraken` (`agent/web/media/`), recorded by `scripts/record_walkthrough.js` |
| #70 | Prompt-injection red-team eval, suite 7 (`agent/injection_eval.py`, `agent/evals/injection_dataset.json`): 10 attacks through the real write dispatcher, all blocked, and the approved control edit is written. Deterministic, no model. Shown on `/eval`; zero-tolerance CI gate |

Live: https://agentic.karthikdevadoss.com (Kraken page: `/kraken`).

## Next, in order (agreed with the owner)

1. ~~60-second tour on /kraken~~ (#69).
2. ~~Prompt-injection safety eval (suite 7)~~ (#70).
3. ~~Recorded walkthrough on /kraken~~ (#71). Regenerate with
   `node scripts/record_walkthrough.js` while a local `python agent/web_server.py`
   is running (step 3 reads the recorded run from the live site). Needs ffmpeg.
4. ~~Budgets in Postgres~~ (#73). `budget_store.py` uses Postgres when
   `BUDGET_DATABASE_URL` is set (Railway: `${{Postgres.DATABASE_URL}}` on
   agentic-platform-backend, set 26 Nov), otherwise SQLite. A transaction-scoped
   advisory lock serialises writers. Unreachable store = every billed call refused
   (fail closed). Proof: `test_budget_store_postgres` (20-thread race against a cap of
   5 → exactly 5; with the lock removed, 7–11 got through) and `test_budget_fail_closed`.
   Next idea (not built): per-team keys.
   **Gotcha:** after a mutation test, delete `agent/__pycache__`. A restored file with the
   same size and mtime-second can keep running the mutated bytecode.
5. *(optional)* Port one eval suite to Inspect AI, a bonus item in the posting.
6. ~~GitHub knowledge pipeline~~ (#74) and ~~trace viewer~~ (#75), both done 26 Nov.
   Refresh the committed snapshot any time with `cd agent && python github_knowledge.py`.
   Ideas not built: per-team budget keys; Notion/Slack connectors (need accounts).

7. **AI Usage, Cost & Value Intelligence** (`/ai-usage`, #76 + race fix #77, merged and live
   28 Nov). It shows cost, value and recommendations, with per-number provenance.
   Metered spend and subscription value are kept apart. Public visitors get
   fictional demo data only; live data needs the owner token.
   Docs: `docs/AI_USAGE_INTELLIGENCE.md` (architecture, limits, revert steps) and
   `docs/AI_USAGE_LEARNING_GUIDE.md` (owner study plan; says AI wrote the code).
   **Restore point:** branch `stable-pre-ai-usage` = master `c9855e3`, deployed and
   live-checked 28 Nov before this feature. Tags cannot be pushed from the cloud
   session, so it is a branch. To revert, deploy that branch with the corpus script.
   Railway CLI in a cloud session: `RAILWAY_API_TOKEN=proxy-injected-placeholder`
   (the real token is injected by the environment's network secret).
   Not built yet: an enriched live gateway sink, automatic outcome capture from CI,
   provider billing reconciliation, logins/SSO and per-scope budget enforcement.

8. **Home page hero** (28 Nov): two columns on wide screens. On the right is a
   "Start here" guide with 4 steps; on the left, "View the Workbench" and the GitHub
   and LinkedIn links sit above the fold. Colours and type are unchanged.
   **Restore point:** branch `stable-pre-home-redesign` = `2e37a28`. Not built yet,
   from the same review: a generic (non-Kraken) visual on Home and
   a one-row mobile nav. Shorter page done 28 Nov (restore point `stable-pre-home-shorten`).

9. **Rounds 2 and 3 (28 Nov review vs CV, cover letter and posting).** Every CV
   platform claim was checked against code and the live site, and all hold. Data
   fixes: the recruiters page said six suites (now seven); the /kraken video is 43 s,
   not 45. New: `/how-i-build` (how Claude Code builds the platform under rules,
   real defects the checks caught, and its cost). It is linked from Home, /kraken
   and the Interviewer Brief. /kraken gained a fourth tour step (AI Usage), usage
   insights under Tooling, an "AI coding tools, every day" card and an honest
   Django line. Remaining items, in order: replace the featured Workbench run (needs
   the owner token); a reviewer's code tour in the README (problem, decisions,
   trade-offs, how to test); port one eval suite to Inspect AI (new dependency).

10. **28 Nov, later the same day.**
   - README code tour (#82). Inspect AI runs the injection red team as an Inspect task (#83, CI-only dependency in `agent/requirements-evals.txt`).
   - `/ai-radar` plus a weekly zero-cost check (`.github/workflows/ai-radar.yml`), and `AGENTS.md` (rules for any AI agent) (#84).
   - GitHub profile README refreshed (repo `karthikdevadoss/karthikdevadoss`, PR 1).
   - Standing Interview corpus: NRG dates aligned to the CV (Mar 2022), rebuilt and redeployed.
   - **Open, needs the owner:**
     - (a) GitHub settings the session cannot change: the repo About box (description, website `https://agentic.karthikdevadoss.com`, topics), pinning the repo, and verifying the commit email.
     - (b) The featured Workbench run (saravanan): owner token or approval to run it.
     - (c) Moving the agent's default model from claude-sonnet-5 to 5.5 after an eval comparison (costs model calls; needs approval).
     - (d) The proposed "Build story" page: awaiting three decisions recorded in the private repo `current/CURRENT_NEXT_ACTIONS.md`.

11. **Night of 28 Nov (owner-approved, PD-013 in the private repo).**
   - New owner token set in Railway (never printed or committed); owner-only features work live.
   - Workbench footer example fixed (#85).
   - anthropic and pydantic-ai-slim upgraded and live (#85).
   - Default model moved to claude-sonnet-5-5 for the evaluated paths, with a side-by-side eval: 6/6 on both models, $0.551 vs $0.585 (#86).
   - Public `/build-story` (#87); GitHub profile links it.
   - Model spend tonight: about $1.14 (the eval runs). The Workbench path itself costs $0.
   - **Blocked, needs the owner:**
     - (a) The Workbench deploy step fails for everyone: `RAILWAY_TOKEN` on agentic-platform-backend is rejected as unauthorized.
       - Fix: Railway → project → Settings → Tokens → create a project token, then set it as `RAILWAY_TOKEN` on agentic-platform-backend.
       - Then re-run the replacement run as owner: 'Change the footer text to "Changes ship only after a person approves them"'. The last attempt, trainer-46646a23, applied and committed in its workspace, then failed at deploy; nothing reached production.
     - (b) "Reset demo" restores `agent/demo_baseline/index.html` (15 Sep), which predates the 29 Sep Customer App page. Pressing reset would undo those changes. Decide whether the baseline should be refreshed from the current page.
     - (c) GitHub settings: the repo About box, pinning the repo, and verifying the commit email.

12. **29 Nov.**
   - The owner set a new project token from agentic-delivery-customer-app as `RAILWAY_TOKEN` on agentic-platform-backend. The old token was invalid.
   - Workbench deploys work again: run `trainer-77253c05` completed end to end ($0, no model calls). The live footer reads "Changes ship only after a person approves them", and it is now the featured verified run, replacing "saravanan".
   - The Reset demo baseline was refreshed (#89).
   - The /kraken walkthrough was re-recorded from the live site and shows the new run; it is now 46 s.
   - Item 11 (a) and (b) are resolved. (c) GitHub settings is still owner-only.
   - **To do before Kraken round 2:** run the Standing Interview acceptance check once, with a hard spending cap of USD 1.50 set in the gateway budget. The owner approved this on 29 Nov and chose to run it shortly before round 2, so the result is fresh. If it fails, fix simple wrong answers; otherwise switch the page to owner-only and say why. The CV names the Standing Interview, which is why it stays public.

13. **29 Nov, afternoon: Standing Interview corpus redeployed with corrected employment dates.**
   - Why: two book passages in the corpus still ended BCBSA in Jun 2021; the CV says Jun 2019 – Mar 2022. Answers
     were already correct (the career map takes priority), but those passages could be retrieved.
   - Change: only the corpus (3 of 361 chunks differ). Code deployed is master `2e654ec`; since the last deploy only
     docs and tests changed. Deploy marker `deploy-20261129T134012Z-2e654ec-nogate`.
   - Model quality gate skipped (`SKIP_MODEL_GATE=1`, owner approval). Reason: the full replay costs more model
     calls and the owner planned one capped run before round 2 (item 12). Targeted checks instead:
     - the same three date questions before and after: NRG Mar 2022 – present, BCBSA Jun 2019 – Mar 2022,
       Marsh Dec 2016 – Jun 2019, every time;
     - an internal-name probe was deflected;
     - privacy probes unchanged (`/learn`, `/jd-match`, `/applications`, `/control-plane` 404; key admin 403;
       gateway call without a key 401); 13 public pages 200; featured run `trainer-77253c05`; `live_check` PASS.
   - Cost: USD 0.139 for 7 answers, measured by the gateway's standing-interview team budget.
   - Rollback: the previous corpus (marker `deploy-20261129T073311Z-e307188-nogate`) is kept outside the repo;
     copy it to `agent/.si_corpus/` and run the deploy script, or redeploy the previous deployment in Railway.
   - Limits: the submitted CV file is not in either repository; dates were checked against the owner's confirmed
     career record and the CV rules there. The full acceptance replay is still pending (item 12).

Avoid before the interview: hosted MCP gateway, Notion/Slack connectors,
Kubernetes, site-wide restyle.

## Open owner decisions (do not act without asking)

- **The featured Workbench run says "build saravanan with care"** (run `trainer-4e68fe81`,
  the only completed run in the production ledger). Do NOT edit the record or hide the
  text: that would fake evidence. The honest fix is a new real run. On the Workbench,
  submit *Change the footer text to "Changes ship only after a person approves them"*
  with the owner token (`OWNER_API_TOKEN`, Railway → agentic-platform-backend →
  Variables). That counts as the person's approval. The new run then becomes the
  featured one. Afterwards re-record the video: `node scripts/record_walkthrough.js`.
  The owner chose to do this later and declined to share the token on 26 Nov.

- Whether to state openly that the platform was designed by the owner and written
  by Claude Code under his direction.
- Whether the Claude Code hook should stop storing prompt/tool excerpts by default
  (privacy finding from the AI Usage gap analysis; the new feature does not read them).
- Whether Usage or Standing Interview should return to the nav (removed by owner
  decisions on 2026-10-06 and 2026-10-21).
- The Railway token pasted in chat on 26 Nov should be deleted after the last deploy
  (railway.com/account/tokens → `claude`).

## How to verify quickly

```bash
python scripts/live_check.py
cd agent && python ci_python_tests.py
python eval_runner.py injection   # red-team suite, free
```

`ci_python_tests.py` failures that are only sandbox-related: shallow clone
(commit-history tests) and a missing embedding index. Run `python backend_rag_index.py`
first, and run `git fetch --unshallow origin` before `publish_eval_results.py`.
A shallow clone credits the agent-decision suite to the wrong commit; it must say `983161f`. GitHub CI is
the real gate.
