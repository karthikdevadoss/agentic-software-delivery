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

const { test, expect } = require("@playwright/test");

// 2026-12-09 (Owner-specified presentation cleanup): seven top-level entries,
// two of them groups rendered as <details> menus.
const TOP_LEVEL = ["Overview", "Workbench", "Incident Triage", "Ask Codebase", "Evals", "Usage & Cost", "More"];
const GROUP_LINKS = {
  "Usage & Cost": [["/usage", "Usage"], ["/ai-usage", "AI Usage Intelligence"]],
  "More": [["/how-i-build", "How I Build"], ["/showcase/senior-java-ai-transformation", "Role Showcase"],
           ["/standing-interview", "Standing Interview"], ["/ai-radar", "AI Radar"], ["/build-story", "Build Story"]],
};
// Left the top level but still served (CV links and deep links point at them).
const OUT_OF_NAV_BUT_SERVED = ["/recruiters", "/interviewer", "/kraken", "/case-study/durable-agent"];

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
  const items = nav.locator(":scope > a, :scope > details > summary");
  return (await items.allTextContents()).map((t) => t.trim());
}

test.describe("Public navigation consistency", () => {
  for (const path of PAGES) {
    test(`${path} renders the seven specified top-level entries in order`, async ({ page }) => {
      await page.goto(path);
      expect(await topLevelLabels(page)).toEqual(TOP_LEVEL);
      for (const [group, links] of Object.entries(GROUP_LINKS)) {
        const menu = page.locator("#top-nav details.nav-group", { has: page.locator("summary", { hasText: group }) });
        for (const [href, label] of links) {
          await expect(menu.locator(`.nav-menu a[href="${href}"]`)).toHaveText(label);
        }
      }
      for (const gone of OUT_OF_NAV_BUT_SERVED) {
        await expect(page.locator(`#top-nav a[href="${gone}"]`)).toHaveCount(0);
      }
    });

    test(`${path} nav is identical after a hard reload (direct navigation vs. in-app state)`, async ({ page }) => {
      await page.goto(path);
      const before = await topLevelLabels(page);
      await page.reload();
      expect(await topLevelLabels(page), `${path}'s nav must not change after a hard reload`).toEqual(before);
    });
  }

  test("real browser journey through both menus, the nav never changes", async ({ page }) => {
    await page.goto("/showcase/senior-java-ai-transformation");
    await page.getByRole("link", { name: "Workbench", exact: true }).click();
    await expect(page).toHaveURL(/\/workbench$/);

    await page.getByRole("link", { name: "Incident Triage", exact: true }).click();
    await expect(page).toHaveURL(/\/triage$/);

    await page.locator("#top-nav summary", { hasText: "Usage & Cost" }).click();
    await page.getByRole("link", { name: "AI Usage Intelligence", exact: true }).click();
    await expect(page).toHaveURL(/\/ai-usage$/);
    await expect(page.locator("#top-nav summary strong", { hasText: "Usage & Cost" })).toBeVisible();

    await page.locator("#top-nav summary", { hasText: "More" }).click();
    await page.getByRole("link", { name: "How I Build", exact: true }).click();
    await expect(page).toHaveURL(/\/how-i-build$/);
    expect(await topLevelLabels(page)).toEqual(TOP_LEVEL);

    await page.getByRole("link", { name: "Overview", exact: true }).click();
    await expect(page).toHaveURL(/\/$/);
  });

  test("a menu opens from the keyboard and closes with Escape", async ({ page }) => {
    await page.goto("/");
    const more = page.locator("#top-nav details.nav-group", { has: page.locator("summary", { hasText: "More" }) });
    await more.locator("summary").focus();
    await page.keyboard.press("Enter");
    await expect(more.locator('.nav-menu a[href="/how-i-build"]')).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(more.locator('.nav-menu a[href="/how-i-build"]')).toBeHidden();
  });

  test("pages that left the top nav are still served", async ({ request }) => {
    for (const path of [...OUT_OF_NAV_BUT_SERVED, "/usage", "/showcase/senior-java-ai-transformation"]) {
      const r = await request.get(path);
      expect(r.status(), `${path} must still be served`).toBe(200);
    }
  });
});
