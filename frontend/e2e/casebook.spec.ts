// Casebook (#166) at 360, 768 and 1280 px in light and dark, with the API answered by the backend's own answers for
// the BCG trials. A page fails if it logs an error, throws, or scrolls sideways, with the data fold open too; and
// "Open in Workbench" lands on the chosen analysis with the example's studies loaded and ready to run.
import { readFileSync } from "node:fs";
import { expect, test, type Page } from "@playwright/test";

const fixture = (name: string): unknown =>
  JSON.parse(readFileSync(new URL(`../src/workbench/fixtures/${name}`, import.meta.url), "utf8"));
const LIST = fixture("examples.json");
const BCG = fixture("example-bcg.json");

const SPEC = {
  columns: [
    { name: "study", label: "Study", description: "A short name for the study, different for each row", example: "Aronson 1948", kind: "label" },
    { name: "ai", label: "Events, treatment", description: "People with the event in the treatment group", example: "4", kind: "count" },
    { name: "n1i", label: "People, treatment", description: "People in the treatment group", example: "123", kind: "count" },
    { name: "ci", label: "Events, control", description: "People with the event in the control group", example: "11", kind: "count" },
    { name: "n2i", label: "People, control", description: "People in the control group", example: "139", kind: "count" },
  ],
  events_totals: [],
  min_studies: 2,
  max_studies: 2000,
  rules: ["At least 2 and at most 2000 studies, one per row."],
};

async function serveApi(page: Page) {
  const json = (body: unknown) => ({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
  await page.route("**/health", (r) => r.fulfill(json({ status: "ok", r_service: true, advisor: false })));
  await page.route("**/api/v1/examples", (r) => r.fulfill(json(LIST)));
  await page.route("**/api/v1/examples/bcg", (r) => r.fulfill(json(BCG)));
  await page.route("**/api/v1/meta-analysis/spec?*", (r) => r.fulfill(json(SPEC)));
}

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
    test(`Casebook at ${String(width)} px, ${theme}`, async ({ page }) => {
      const errors = watch(page);
      await serveApi(page);
      await page.emulateMedia({ colorScheme: theme });
      await page.setViewportSize({ width, height: 900 });
      await page.goto("#/workbench/casebook");
      await expect(page.getByRole("heading", { level: 2, name: "BCG vaccine trials" })).toBeVisible();
      await expect(page.getByText("1 example", { exact: true })).toBeVisible();
      await noSidewaysScroll(page);
      await page.getByText("The data, 13 rows").click();
      await expect(page.getByRole("link", { name: "Download it as CSV" })).toBeVisible();
      await noSidewaysScroll(page);
      expect(errors).toEqual([]);
    });
  }
}

test("Casebook opens the chosen analysis in the Workbench with the example loaded", async ({ page }) => {
  const errors = watch(page);
  await serveApi(page);
  await page.goto("#/workbench/casebook");
  await page.getByRole("combobox", { name: "Analysis to run" }).selectOption({ label: "Peto odds ratio, pooled with a common effect model (Peto)" });
  await page.getByRole("link", { name: "Open in Workbench" }).click();
  await expect(page.getByRole("heading", { name: "13 studies ready to run" })).toBeVisible();
  await expect(page.locator(".wb-title").first()).toHaveText("Peto odds ratio, pooled with a common effect model (Peto)");
  expect(errors).toEqual([]);
});

test("Casebook without its server", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.route("**/health", (r) => r.abort());
  await page.goto("#/workbench/casebook");
  await expect(page.getByRole("heading", { name: "The Workbench needs its server" })).toBeVisible();
  await noSidewaysScroll(page);
  expect(errors).toEqual([]);
});
