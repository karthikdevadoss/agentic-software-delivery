// Public engineering navigation consistency (real production defect,
// found and fixed same-day as this spec: "Role Showcase" was completely
// absent from all 6 core engineering pages -- each page hand-copied its
// own independently-drifting <nav> block. Root cause + architectural fix:
// agent/web/nav.js is now the ONE canonical source every page renders
// from (see docs/ai/AI_ENGINEERING_QUALITY_LEDGER.yaml AEQ-024).
//
// General invariant this spec proves in a real browser (rendered DOM,
// not raw HTML source -- e2e/link-integrity.spec.js and
// agent/test_nav_frontend.js already cover the static-source layer):
// EVERY recruiter-facing engineering surface must render the SAME
// canonical set of intended public engineering destinations; only
// current-page state (bold/marked) may differ.
//
// 2026-12-09 Owner brief (Interview Readiness cleanup, section 2): the nav is
//   Overview, Workbench, Incident Triage, Ask Codebase, Evals,
//   Usage & Cost (Usage, AI Usage Intelligence),
//   More (How I Build, Role Showcase, Standing Interview, AI Radar, Build Story).
// For Recruiters and Interviewer Brief left the nav; their pages stay served.

const { test, expect } = require("@playwright/test");

const TOP_LEVEL = ["Overview", "Workbench", "Incident Triage", "Ask Codebase", "Evals", "Usage & Cost", "More"];
const USAGE_ITEMS = [["Usage", "/usage"], ["AI Usage Intelligence", "/ai-usage"]];
// Standing Interview is gated (shown only when the instance has a corpus), so
// it is checked separately rather than required here.
const MORE_ITEMS = [["How I Build", "/how-i-build"], ["Role Showcase", "/showcase/senior-java-ai-transformation"],
                    ["AI Radar", "/ai-radar"], ["Build Story", "/build-story"]];
const REMOVED_LABELS = ["For Recruiters", "Interviewer Brief", "Dashboard", "Learn", "JD Match"];

const PAGES = [
  "/",
  "/workbench",
  "/triage",
  "/triage/scenario-b",
  "/triage/scenario-c",
  "/usage",
  "/ask-codebase",
  "/case-study/durable-agent",
  "/showcase/senior-java-ai-transformation",
  "/recruiters",
  "/interviewer",
  "/eval",
  "/ai-usage",
  "/how-i-build",
  "/ai-radar",
  "/build-story",
];

async function topLevelLabels(page) {
  const nav = page.locator("#top-nav");
  await expect(nav.locator(":scope > a")).not.toHaveCount(0, { timeout: 10_000 });
  return nav.locator(":scope > a, :scope > details > summary").allTextContents();
}

test.describe("Public navigation consistency", () => {
  for (const path of PAGES) {
    test(`${path} renders the specified primary navigation and both menus`, async ({ page }) => {
      await page.goto(path);
      const labels = (await topLevelLabels(page)).map((l) => l.trim());
      expect(labels, `${path}'s primary navigation`).toEqual(TOP_LEVEL);
      const all = (await page.locator("#top-nav a").allTextContents()).map((l) => l.trim());
      for (const removed of REMOVED_LABELS) {
        expect(all, `${path}'s nav must NOT include "${removed}"`).not.toContain(removed);
      }
      for (const [label, href] of [...USAGE_ITEMS, ...MORE_ITEMS]) {
        await expect(page.locator(`#top-nav .nav-menu a[href="${href}"]`), `${path}: ${label}`).toHaveText(label);
      }
    });

    test(`${path} nav is identical after a hard reload (direct navigation vs. in-app state)`, async ({ page }) => {
      await page.goto(path);
      const before = await topLevelLabels(page);
      await page.reload();
      const after = await topLevelLabels(page);
      expect(after, `${path}'s nav must not change after a hard reload`).toEqual(before);
    });
  }

  test("menus open on click, close on Escape and on an outside click, one at a time", async ({ page }) => {
    await page.goto("/");
    const usage = page.locator("#top-nav details.nav-group", { hasText: "Usage & Cost" });
    const more = page.locator("#top-nav details.nav-group", { hasText: "More" });
    await expect(usage.locator(".nav-menu")).toBeHidden();
    await usage.locator("summary").click();
    await expect(usage.locator('.nav-menu a[href="/ai-usage"]')).toBeVisible();
    await more.locator("summary").click();
    await expect(more.locator('.nav-menu a[href="/how-i-build"]')).toBeVisible();
    await expect(usage.locator(".nav-menu")).toBeHidden();
    await page.keyboard.press("Escape");
    await expect(more.locator(".nav-menu")).toBeHidden();
    await expect(more.locator("summary")).toBeFocused();
    await more.locator("summary").click();
    await page.locator("h1").click();
    await expect(more.locator(".nav-menu")).toBeHidden();
  });

  test("menus are keyboard-operable", async ({ page }) => {
    await page.goto("/");
    const more = page.locator("#top-nav details.nav-group", { hasText: "More" });
    await more.locator("summary").focus();
    await page.keyboard.press("Enter");
    await expect(more.locator('.nav-menu a[href="/build-story"]')).toBeVisible();
  });

  test("a page inside a menu marks that menu as current", async ({ page }) => {
    await page.goto("/ai-radar");
    await expect(page.locator("#top-nav details.nav-group summary strong")).toHaveText("More");
    await page.goto("/ai-usage");
    await expect(page.locator("#top-nav details.nav-group summary strong")).toHaveText("Usage & Cost");
    await page.goto("/workbench");
    await expect(page.locator("#top-nav > a strong")).toHaveText("Workbench");
  });

  test("Standing Interview appears in More only when the instance reports a loaded corpus", async ({ page, request }) => {
    const status = await (await request.get("/api/standing-interview/status")).json();
    await page.goto("/");
    const link = page.locator('#top-nav .nav-menu a[href="/standing-interview"]');
    await expect(link).toHaveCount(1);
    if (status.loaded) {
      await expect(link).not.toHaveAttribute("hidden", "");
    } else {
      await expect(link).toHaveAttribute("hidden", "");
    }
  });

  test("real browser journey through the menus: Overview -> Role Showcase -> Usage -> Incident Triage", async ({ page }) => {
    await page.goto("/");
    await page.locator("#top-nav summary", { hasText: "More" }).click();
    await page.locator("#top-nav").getByRole("link", { name: "Role Showcase", exact: true }).click();
    await expect(page).toHaveURL(/\/showcase\/senior-java-ai-transformation$/);

    await page.locator("#top-nav summary", { hasText: "Usage & Cost" }).click();
    await page.locator("#top-nav").getByRole("link", { name: "Usage", exact: true }).click();
    await expect(page).toHaveURL(/\/usage$/);

    await page.locator("#top-nav").getByRole("link", { name: "Incident Triage", exact: true }).click();
    await expect(page).toHaveURL(/\/triage$/);

    await page.locator("#top-nav").getByRole("link", { name: "Overview", exact: true }).click();
    await expect(page).toHaveURL(/\/$/);
  });

  test("pages that left the nav stay reachable by direct link", async ({ request }) => {
    for (const path of ["/recruiters", "/interviewer", "/kraken", "/dashboard", "/case-study/durable-agent"]) {
      const r = await request.get(path);
      expect(r.status(), `${path} must still be served`).toBe(200);
    }
  });
});
