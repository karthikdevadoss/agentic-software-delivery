// /how-i-build (2026-11-28): how the platform is built with an AI coding agent.
const { test, expect } = require("@playwright/test");

test.describe("How I build with AI agents", () => {
  test("renders the authorship statement, the rules and the caught defects", async ({ page }) => {
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto("/how-i-build");
    await expect(page.locator("h1")).toHaveText("How I build with AI coding agents");
    // 2026-12-09 Owner brief, section 7: the approved involvement statement.
    await expect(page.locator(".iv-lede")).toContainText("Claude Code performs much of the implementation under my direction");
    await expect(page.locator(".hb-rules li")).toHaveCount(7);
    await expect(page.locator(".hb-caught tbody tr")).toHaveCount(4);
    await expect(page.locator("#top-nav a").first()).toBeVisible();
    expect(errors).toEqual([]);
  });

  test("is reachable from Home, /kraken and the Interviewer Brief", async ({ page }) => {
    for (const from of ["/", "/kraken", "/interviewer"]) {
      await page.goto(from);
      // A link in the page body; the same page also sits in the nav's More menu (2026-12-09).
      await expect(page.locator('a[href="/how-i-build"]:not(#top-nav a)').first(), from).toBeVisible();
    }
  });

  test("no horizontal scroll on a phone", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/how-i-build");
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  });
});
