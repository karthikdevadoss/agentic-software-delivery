// /build-story (2026-11-28): git history, roles, cost with sources, rework.
const { test, expect } = require("@playwright/test");

test.describe("Build story", () => {
  test("renders figures, chart, roles, labelled costs and rework", async ({ page }) => {
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto("/build-story");
    await expect(page.locator("h1")).toHaveText("How this platform was built");
    await expect(page.locator("#bs-tiles .bs-tile")).toHaveCount(6);
    await expect(page.locator("#bs-chart svg")).toBeVisible();
    await expect(page.locator("#bs-roles .bs-role")).toHaveCount(5);
    await expect(page.locator("#bs-spend")).toContainText("owner-entered");
    await expect(page.locator("#bs-spend-total")).toContainText("$810–900");
    await expect(page.locator("#bs-ledger-gaps")).toContainText("lower bound");
    await expect(page.locator("#bs-rework li").first()).toBeVisible();
    expect(errors).toEqual([]);
  });

  test("is linked from Home, /how-i-build and /kraken", async ({ page }) => {
    for (const from of ["/", "/how-i-build", "/kraken"]) {
      await page.goto(from);
      // A link in the page body; the same page also sits in the nav's More menu (2026-12-09).
      await expect(page.locator('a[href="/build-story"]:not(#top-nav a)').first(), from).toBeVisible();
    }
  });

  test("no horizontal scroll on a phone", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/build-story");
    await expect(page.locator("#bs-tiles .bs-tile").first()).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  });
});
