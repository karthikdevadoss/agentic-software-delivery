// /ai-radar (2026-11-28): adopt / trial / assess / hold with running vs latest versions.
const { test, expect } = require("@playwright/test");

test.describe("AI radar", () => {
  test("renders the four rings with evidence-linked entries", async ({ page }) => {
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto("/ai-radar");
    await expect(page.locator("h1")).toHaveText("AI radar");
    for (const ring of ["Adopt", "Trial", "Assess", "Hold"]) {
      await expect(page.locator(`section.ar-ring[aria-label="${ring}"] .ar-card`).first()).toBeVisible();
    }
    // every adopt card links to at least one file in the repository
    const adopt = page.locator('section.ar-ring[aria-label="Adopt"] .ar-card');
    const n = await adopt.count();
    for (let i = 0; i < n; i++) {
      await expect(adopt.nth(i).locator(".ar-ev a").first()).toHaveAttribute("href", /github\.com\/karthikdevadoss\/agentic-software-delivery\/blob\/master\//);
    }
    await expect(page.locator("#ar-checked")).toContainText("Versions checked");
    expect(errors).toEqual([]);
  });

  test("is linked from Home, /how-i-build and /kraken", async ({ page }) => {
    for (const from of ["/", "/how-i-build", "/kraken"]) {
      await page.goto(from);
      // A link in the page body; the same page also sits in the nav's More menu (2026-12-09).
      await expect(page.locator('a[href="/ai-radar"]:not(#top-nav a)').first(), from).toBeVisible();
    }
  });

  test("no horizontal scroll on a phone", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/ai-radar");
    await expect(page.locator(".ar-card").first()).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  });
});
