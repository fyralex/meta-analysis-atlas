// Proof (#167) at 360, 768 and 1280 px in light and dark, reading a recorded results file (the validation run's
// proof.json). A page fails if it logs an error, throws, or scrolls sideways, with the fold open too; without a
// results file it says so.
import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";

const PROOF = readFileSync(new URL("../src/workbench/fixtures/proof.json", import.meta.url), "utf8");

const serveProof = (page: Page) =>
  page.route("**/proof.json", (r) => r.fulfill({ status: 200, contentType: "application/json", body: PROOF }));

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
    test(`Proof at ${String(width)} px, ${theme}`, async ({ page }) => {
      const errors = watch(page);
      await serveProof(page);
      await page.emulateMedia({ colorScheme: theme });
      await page.setViewportSize({ width, height: 900 });
      await page.goto("#/workbench/proof");
      await expect(page.getByRole("heading", { name: "All 54 runnable analyses pass" })).toBeVisible();
      await expect(page.getByRole("table", { name: /Each runnable analysis/ })).toBeVisible();
      await expect(page.getByRole("table", { name: "Published values on other data" })).toBeVisible();
      await noSidewaysScroll(page);
      await page.getByText("What these checks don't cover").click();
      await expect(page.getByText(/Published values exist for 13 of the 54 analyses/)).toBeVisible();
      await noSidewaysScroll(page);
      expect(errors).toEqual([]);
    });
  }
}

test("Proof without a results file", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route("**/proof.json", (r) => r.fulfill({ status: 404, body: "" }));
  await page.goto("#/workbench/proof");
  await expect(page.getByRole("heading", { name: "No results file here" })).toBeVisible();
  await noSidewaysScroll(page);
  expect(errors).toEqual([]);
});
