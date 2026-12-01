import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import type { Example, ExampleList } from "../types/api";
import bcg from "./fixtures/example-bcg.json";
import listed from "./fixtures/examples.json";
import normand from "./fixtures/example-normand1999.json";
import steurer from "./fixtures/example-steurer2006.json";
import { openHref, pathwayTitle, readPathway, RUNNABLE } from "./pathway";

// Casebook (#166), with the API answered here by the backend's own answers for GET /api/v1/examples and
// GET /api/v1/examples/bcg (the BCG trials, backend/examples/bcg).

const PAGE = { timeout: 15_000 };
const EXAMPLE: Example = bcg;
const LIST: ExampleList = listed;
// the backend's answer for GET /api/v1/examples/normand1999 (#198), a continuous outcome
const NORMAND: Example = normand;
// the backend's answer for GET /api/v1/examples/steurer2006 (#199), a table of precomputed log hazard ratios
const STEURER: Example = steurer;

type Answer = { status: number; body: unknown } | "offline";

function serve(route: (url: string) => Answer) {
  const fetcher = vi.fn((input: string) => {
    const answer = route(input);
    if (answer === "offline") return Promise.reject(new TypeError("Failed to fetch"));
    return Promise.resolve(
      new Response(JSON.stringify(answer.body), { status: answer.status, headers: { "Content-Type": "application/json" } }),
    );
  });
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}

const healthy = (url: string): Answer => {
  if (url === "/health") return { status: 200, body: { status: "ok", r_service: true, advisor: false } };
  if (url === "/api/v1/examples") return { status: 200, body: LIST };
  if (url === "/api/v1/examples/bcg") return { status: 200, body: EXAMPLE };
  return { status: 404, body: { code: "not_found", message: "Not found." } };
};

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Casebook", PAGE, () => {
  it("sits under the Workbench and says how many examples there are", async () => {
    serve(healthy);
    renderAt("/workbench/casebook");
    const inside = screen.getByRole("navigation", { name: "Workbench" });
    expect(within(inside).getByRole("link", { name: "Casebook: published examples" })).toHaveClass("active");
    expect(await screen.findByText("1 example")).toBeInTheDocument();
    expect(screen.getByText(/so far\. More come as more analyses become runnable\./)).toBeInTheDocument();
  });

  it("shows each example's title, summary, description and sources, as the backend gives them", async () => {
    serve(healthy);
    renderAt("/workbench/casebook");
    const card = await screen.findByRole("article", { name: "BCG vaccine trials" });
    expect(within(card).getByText(EXAMPLE.summary)).toBeInTheDocument();
    expect(within(card).getByText(EXAMPLE.description)).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: EXAMPLE.source.citation })).toHaveAttribute("href", EXAMPLE.source.url);
    expect(within(card).getByRole("link", { name: EXAMPLE.data_from.citation })).toHaveAttribute(
      "href",
      EXAMPLE.data_from.url,
    );
    // one link for each place its published values are printed
    for (const p of EXAMPLE.published) {
      expect(within(card).getByRole("link", { name: p.where })).toHaveAttribute("href", p.url);
    }
    // counted against the runnable analyses for its own datatype and outcome: all 12 arm-level binary ones, not 12
    // of the 20 binary ones (#199 added 8 for precomputed estimates)
    const binary = RUNNABLE.filter((p) => p.outcome === "Binary" && p.datatype === "Arm-level summary data").length;
    expect(binary).toBe(12);
    expect(
      within(card).getByText(`All ${String(binary)} runnable analyses for a binary outcome from arm-level summary data`),
    ).toBeInTheDocument();
  });

  it("counts a continuous example against the runnable analyses for a continuous outcome (#198)", async () => {
    const { id, title, summary, source, count, runs_with, published_for } = NORMAND;
    const both: ExampleList = {
      count: 2,
      examples: [...LIST.examples, { id, title, summary, source, count, runs_with, published_for }],
    };
    serve((url) => {
      if (url === "/api/v1/examples") return { status: 200, body: both };
      if (url === "/api/v1/examples/normand1999") return { status: 200, body: NORMAND };
      return healthy(url);
    });
    renderAt("/workbench/casebook");
    const card = await screen.findByRole("article", { name: NORMAND.title });
    const continuous = RUNNABLE.filter((p) => p.outcome === "Continuous" && p.datatype === "Arm-level summary data").length;
    expect(continuous).toBe(12);
    expect(
      within(card).getByText(
        `All ${String(continuous)} runnable analyses for a continuous outcome from arm-level summary data`,
      ),
    ).toBeInTheDocument();
  });

  it("counts a table of precomputed estimates against its own metric's analyses (#199)", async () => {
    const { id, title, summary, source, count, runs_with, published_for } = STEURER;
    const both: ExampleList = {
      count: 2,
      examples: [...LIST.examples, { id, title, summary, source, count, runs_with, published_for }],
    };
    serve((url) => {
      if (url === "/api/v1/examples") return { status: 200, body: both };
      if (url === "/api/v1/examples/steurer2006") return { status: 200, body: STEURER };
      return healthy(url);
    });
    renderAt("/workbench/casebook");
    const card = await screen.findByRole("article", { name: STEURER.title });
    // the two hazard ratio analyses, not 2 of the 30 for precomputed estimates
    expect(RUNNABLE.filter((p) => p.datatype === "Precomputed estimate")).toHaveLength(30);
    expect(STEURER.runs_with.map((p) => p.metric)).toEqual(["HR", "HR"]);
    expect(within(card).getByText("Both runnable analyses for precomputed estimates of this metric")).toBeInTheDocument();
    const select = within(card).getByRole("combobox", { name: "Analysis to run" });
    expect(within(select).getAllByRole("option").map((o) => o.textContent)).toEqual([
      "Hazard ratio from precomputed estimates, pooled with a common effect model (inverse variance)",
      "Hazard ratio from precomputed estimates, pooled with random effects (inverse variance)",
    ]);
  });

  it("offers every analysis the example runs with, starting with one that has published values", async () => {
    serve(healthy);
    renderAt("/workbench/casebook");
    const select = await screen.findByRole("combobox", { name: "Analysis to run" });
    const options = within(select).getAllByRole("option");
    expect(options.map((o) => o.textContent)).toEqual(EXAMPLE.runs_with.map(pathwayTitle));
    const first = EXAMPLE.runs_with[Number((select as HTMLSelectElement).value)];
    expect(EXAMPLE.published.some((p) => p.pathway.model === first?.model && p.pathway.method === first.method && p.pathway.metric === first.metric)).toBe(true);
  });

  it("opens the chosen analysis in the Workbench, naming the example to load", async () => {
    serve(healthy);
    renderAt("/workbench/casebook");
    const select = await screen.findByRole("combobox", { name: "Analysis to run" });
    const peto = EXAMPLE.runs_with.findIndex((p) => p.method === "PETO");
    fireEvent.change(select, { target: { value: String(peto) } });
    const open = screen.getByRole("link", { name: "Open in Workbench" });
    const address = new URL(open.getAttribute("href") ?? "", "http://x");
    expect(address.pathname).toBe("/workbench");
    expect(address.searchParams.get("example")).toBe("bcg");
    // its published values state no level, so it opens at the Workbench's 95% (#187)
    expect(address.searchParams.has("level")).toBe(false);
    expect(readPathway(address.searchParams)).toEqual(EXAMPLE.runs_with[peto]);
    expect(screen.getByRole("link", { name: "See its checks in Proof" })).toHaveAttribute("href", "/workbench/proof");
  });

  it("opens an analysis at the level of its published values, and only that analysis (#187)", () => {
    const [published] = EXAMPLE.published;
    if (!published) throw new Error("the fixture has published values");
    const at90: Example = { ...EXAMPLE, published: [{ ...published, level: 90 }] };
    const runs = (p: (typeof EXAMPLE.runs_with)[number]) =>
      p.model === published.pathway.model && p.method === published.pathway.method && p.metric === published.pathway.metric;
    const withValues = EXAMPLE.runs_with.find(runs);
    const without = EXAMPLE.runs_with.find((p) => !runs(p));
    if (!withValues || !without) throw new Error("the fixture runs with both kinds");
    const level = (p: typeof withValues) => new URL(openHref(at90, p), "http://x").searchParams.get("level");
    expect(level(withValues)).toBe("90");
    expect(level(without)).toBeNull();
  });

  it("opens an analysis with the estimator its published values use, and only that analysis (#198)", () => {
    const [published] = EXAMPLE.published;
    if (!published) throw new Error("the fixture has published values");
    const withDl: Example = { ...EXAMPLE, published: [{ ...published, estimator: "DL" }] };
    const runs = (p: (typeof EXAMPLE.runs_with)[number]) =>
      p.model === published.pathway.model && p.method === published.pathway.method && p.metric === published.pathway.metric;
    const withValues = EXAMPLE.runs_with.find(runs);
    const without = EXAMPLE.runs_with.find((p) => !runs(p));
    if (!withValues || !without) throw new Error("the fixture runs with both kinds");
    const estimator = (e: Example, p: typeof withValues) => new URL(openHref(e, p), "http://x").searchParams.get("estimator");
    expect(estimator(withDl, withValues)).toBe("DL");
    expect(estimator(withDl, without)).toBeNull();
    expect(estimator(EXAMPLE, withValues)).toBeNull(); // the fixture's own values use the default
  });

  it("keeps the data behind a fold, with every row and a CSV download", async () => {
    serve(healthy);
    renderAt("/workbench/casebook");
    const summary = await screen.findByText(`The data, ${String(EXAMPLE.studies.length)} rows`);
    const fold = summary.closest("details");
    expect(fold).not.toHaveAttribute("open");
    const table = within(fold as HTMLElement).getByRole("table", { hidden: true });
    expect(within(table).getAllByRole("row", { hidden: true })).toHaveLength(EXAMPLE.studies.length + 1);
    expect(within(table).getByText("Aronson 1948")).toBeInTheDocument();
    expect(within(fold as HTMLElement).getByRole("link", { name: "Download it as CSV", hidden: true })).toHaveAttribute(
      "href",
      "/api/v1/examples/bcg/studies.csv",
    );
  });

  it("says the Workbench needs its server when there is none, as on GitHub Pages", async () => {
    serve(() => "offline");
    renderAt("/workbench/casebook");
    expect(await screen.findByRole("heading", { name: "The Workbench needs its server" })).toBeInTheDocument();
  });

  it("says so when the examples can't be read", async () => {
    serve((url) =>
      url === "/api/v1/examples"
        ? { status: 500, body: { code: "internal_error", message: "Something went wrong on the server." } }
        : healthy(url),
    );
    renderAt("/workbench/casebook");
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Something went wrong on the server.");
    });
  });
});
