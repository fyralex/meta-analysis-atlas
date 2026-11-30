// Map history (#192) at 360, 768 and 1280 px in light and dark, reading a recorded history file (what
// scripts/map_history.py wrote on 2026-11-30). A page fails if it logs an error, throws, or scrolls sideways, with
// the folds open too; without a history file it says so.
import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";

const HISTORY = readFileSync(new URL("../src/atlas/fixtures/map-history.json", import.meta.url), "utf8");

const serveHistory = (page: Page) =>
  page.route("**/map-history.json", (r) => r.fulfill({ status: 200, contentType: "application/json", body: HISTORY }));

function watch(page: Page): string[] {
  const errors: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error") errors.push(m.text());
  });
  page.on("pageerror", (e) => errors.push(e.message));
  return errors;
}

async function noSidewaysScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow, "the page scrolls sideways").toBeLessThanOrEqual(0);
}

for (const width of [360, 768, 1280]) {
  for (const theme of ["light", "dark"] as const) {
    test(`Map history at ${String(width)} px, ${theme}`, async ({ page }) => {
      const errors = watch(page);
      await serveHistory(page);
      await page.emulateMedia({ colorScheme: theme });
      await page.setViewportSize({ width, height: 900 });
      await page.goto("#/atlas/history");
      await expect(page.getByRole("heading", { name: "540 pathways today" })).toBeVisible();
      await expect(page.getByRole("heading", { name: "v0.1.2 · 19 November 2026" })).toBeVisible();
      await noSidewaysScroll(page);
      for (const fold of await page.locator("details > summary").all()) await fold.click();
      await expect(page.getByText("Two groups (pairwise) · Arm-level summary data · Binary, then:").first()).toBeVisible();
      await noSidewaysScroll(page);
      expect(errors).toEqual([]);
    });
  }
}

test("Map history without a history file", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route("**/map-history.json", (r) => r.fulfill({ status: 404, body: "" }));
  await page.goto("#/atlas/history");
  await expect(page.getByRole("heading", { name: "No history file here" })).toBeVisible();
  await noSidewaysScroll(page);
  expect(errors).toEqual([]);
});
