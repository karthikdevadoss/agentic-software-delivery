// Usage / Session History journey E2E (Phase 2). Uses real, permanent
// historical session ids from this project's own live event ledger
// (the same convention already used by agent/test_session_history.py) --
// not fixtures, since Usage has no meaningful synthetic-data mode.
//
// Escaped-defect coverage (Owner-found, 2026-09-11):
//   - Quality vs. Evidence Coverage conflation
//   - reconstructed 12h-window semantics implying continuous work
//   - giant raw-prompt session title
//   - known-cost vs. aggregate-only vs. not-captured cost states

const { test, expect } = require("@playwright/test");

const KNOWN_COST_SESSION = "trainer-4733d1c0"; // real workbench_run, EXACT tokens + ACTUAL cost
const AGGREGATE_ONLY_SESSION = "v2-shadow-trial-3-uncertainty-2026-09-11"; // real v2_trial, AGGREGATE_ONLY tokens
const RECONSTRUCTED_SESSION = "claude-code-session-73e068c1-p0-eventledger-task"; // real claude_code, NOT_CAPTURED tokens, long original prompt

// Session-detail computes a real cohort comparison (multiple sequential
// queries over a remote Postgres TCP proxy) -- measured ~3s in practice,
// so the summary panel needs more than Playwright's 5s assertion default,
// especially under parallel test execution.
const DETAIL_LOAD_TIMEOUT = { timeout: 15_000 };

// The three session-detail tests read specific real sessions from the live
// event ledger. A local server or a fresh CI runner has no ledger, so there
// they are SKIPPED with this reason (reported as skipped, never as passed);
// they run against production (PLAYWRIGHT_BASE_URL) or with a ledger
// connection (EVENT_LEDGER_DATABASE_URL).
// 2026-12-10: raw usage logs and session details are owner-only. These tests
// therefore also need E2E_OWNER_TOKEN (the server's OWNER_API_TOKEN); without
// it they are SKIPPED with that reason, and the anonymous test below runs.
const OWNER_TOKEN = process.env.E2E_OWNER_TOKEN || "";
const HAS_LIVE_LEDGER = Boolean(OWNER_TOKEN && (process.env.PLAYWRIGHT_BASE_URL || process.env.EVENT_LEDGER_DATABASE_URL));
const NO_LEDGER_REASON = "needs the live event ledger (PLAYWRIGHT_BASE_URL or EVENT_LEDGER_DATABASE_URL) and E2E_OWNER_TOKEN";

test.describe("Usage for a public visitor", () => {
  test("raw usage logs are owner-only; the budget caps and public views are offered instead", async ({ page, request }) => {
    expect((await request.get("/api/sessions")).status()).toBe(401);
    expect((await request.get("/api/sessions/history")).status()).toBe(401);
    expect((await request.get("/api/sessions/history/any-session")).status()).toBe(401);
    await page.goto("/usage");
    await expect(page.locator("#usage-owner-only")).toContainText("visible to the platform owner only");
    await expect(page.locator('#usage-owner-only a[href="/ai-usage"]')).toBeVisible();
    await expect(page.locator(".session-row")).toHaveCount(0);
  });
});

test.describe("Usage / Session History journey (owner)", () => {
  test.use({ extraHTTPHeaders: OWNER_TOKEN ? { "X-Owner-Token": OWNER_TOKEN } : {} });

  test("historical list shows real sessions and Session History panel", async ({ page }) => {
    test.skip(!OWNER_TOKEN, "owner-only page: set E2E_OWNER_TOKEN");
    await page.goto("/usage");
    await expect(page.getByRole("heading", { name: "Session History" })).toBeVisible();
    await expect(page.getByRole("button", { name: /LOAD MORE/i })).toBeVisible();
  });

  test("known-cost Workbench run: tokens and actual cost are visible, Quality != Evidence Coverage", async ({ page }) => {
    test.skip(!HAS_LIVE_LEDGER, NO_LEDGER_REASON);
    await page.goto(`/usage/session/${KNOWN_COST_SESSION}`);
    const summary = page.locator(".session-summary-panel");
    await expect(summary).toBeVisible(DETAIL_LOAD_TIMEOUT);
    await expect(summary).toContainText(/37,?340/);
    await expect(summary).toContainText(/ACTUAL COST/i);

    // The exact real Owner-found defect: Quality and Evidence Coverage
    // must be two visibly separate stats, never "Quality / N% coverage".
    await expect(summary).toContainText("Evidence Coverage");
    const summaryText = await summary.innerText();
    expect(summaryText).not.toMatch(/Quality[\s\S]{0,30}%\s*coverage/i);

    // Comparison metrics beyond a bare cohort-size sentence.
    await expect(page.locator("main")).toContainText(/vs\. cohort median/i);
  });

  test("aggregate-only benchmark session: labeled honestly, no fabricated USD cost", async ({ page }) => {
    test.skip(!HAS_LIVE_LEDGER, NO_LEDGER_REASON);
    await page.goto(`/usage/session/${AGGREGATE_ONLY_SESSION}`);
    const summary = page.locator(".session-summary-panel");
    await expect(summary).toBeVisible(DETAIL_LOAD_TIMEOUT);
    await expect(page.locator("main")).toContainText(/aggregate only/i);
    await expect(page.locator("main")).toContainText(/COST UNAVAILABLE/i);
    const bodyText = await page.locator("body").innerText();
    expect(bodyText).not.toMatch(/\$0\.00\b/);
  });

  test("Claude Code session: NOT CAPTURED, COST UNAVAILABLE, neutral title, prompt text private", async ({ page }) => {
    test.skip(!HAS_LIVE_LEDGER, NO_LEDGER_REASON);
    await page.goto(`/usage/session/${RECONSTRUCTED_SESSION}`);
    const summary = page.locator(".session-summary-panel");
    await expect(summary).toBeVisible(DETAIL_LOAD_TIMEOUT);
    await expect(page.locator("main")).toContainText(/NOT CAPTURED/i);
    await expect(page.locator("main")).toContainText(/COST UNAVAILABLE/i);

    // Automation Sprint 4: the owner's prompts are private. The title is a
    // neutral label and the raw-capture section no longer exists for Claude
    // Code sessions; only the prompt count and a privacy note are shown.
    await expect(page.locator(".session-goal")).toHaveText("Claude Code development session");
    await expect(page.locator(".raw-capture-details")).toHaveCount(0);
    await expect(page.locator("main")).toContainText(/Prompt text is private/);
  });
});
