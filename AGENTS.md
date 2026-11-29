# Instructions for any AI agent working in this repository

This file is for every AI agent and coding tool (Claude Code, Codex, Grok, ChatGPT,
Gemini, Cursor and others). The same rules apply whichever model is working.

1. **Start here.** Read `START_HERE.md`, then follow `CLAUDE.md`. Despite its
   name, `CLAUDE.md` holds the project's engineering rules for **all** agents.
   For example, a new test counts only after it has been seen failing, skipped
   is not passed, and numbers are computed, never judged.
2. **Nothing lives only in your session.** Every change, decision and finding
   is committed **and pushed** before you stop. A local commit is not saved.
   The owner switches between AI systems, so the next agent must be able to
   continue from git alone, without the owner repeating anything.
   **To learn the platform** (for teaching, review or planning), read
   `docs/context/PROJECT_CONTEXT_INDEX.md` first: every capability with what,
   why, vocabulary, code, tests, live state and limits. A change that adds or
   changes a capability updates that file in the same pull request; CI checks it.
3. **Keep the AI radar current; no reminder needed.** A weekly GitHub Action
   (`.github/workflows/ai-radar.yml`) checks the tools this platform uses
   against their latest releases, at zero model cost. When it opens or updates
   an issue labelled `ai-radar`, triage it before starting new feature work:
   - read only the issue (it is short) and the radar entries it names;
   - for each item, update `agent/ai_radar/radar.json`: change the ring,
     summary or `last_reviewed` date, or decide to upgrade;
   - upgrades and platform changes need the owner's approval; propose them,
     don't do them silently;
   - refresh the build story figures (`python scripts/build_story_data.py`,
     needs full git history) and update `agent/build_story/source.json` if
     the owner gave new figures;
   - commit, push and close the issue with one line per decision.
   The public page `/ai-radar` shows the result. Never mark something as
   `adopt` unless the code really uses it; `agent/test_ai_radar.py` checks
   every evidence path.
4. **Be honest.** Never fabricate a metric, a result or an experience. Unknown
   stays unknown. Effort and cost figures carry where they came from.
5. **Spend tokens where judgement is needed.** Scripts, greps and tests do the
   mechanical work; a model reads their short output, not raw bulk.
