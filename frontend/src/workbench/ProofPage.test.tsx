import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import recorded from "./fixtures/proof.json";
import { pathwayShort, RUNNABLE } from "./pathway";
import { checkPassed, loadProof, PROOF_URL, publishedElsewhere, rows, type Proof } from "./proof";

// Proof (#167), read from a results file the validation run wrote (2026-12-01, with #185's checks, #198's
// continuous pathways and #199's precomputed ones: 54 of 54 pass),
// with "uncommitted_changes" set to false, as in a release's run.

const PAGE = { timeout: 15_000 };
const RUN = recorded as Proof;
const copy = (): Proof => structuredClone(RUN);
// Curtis's data (#198): the random-effects ratio of means (DerSimonian-Laird), on the log scale as metadat prints it
const CURTIS_LINE = [
  "experiments on elevated CO2 and woody plant mass (Hedges, Gurevitch & Curtis 1999)",
  "95%",
  "0.2519",
  "0.2519",
  "Pass",
];

function serve(body: unknown, status = 200, type = "application/json") {
  const fetcher = vi.fn((input: string) => {
    if (input !== PROOF_URL) return Promise.reject(new TypeError("Failed to fetch"));
    const text = typeof body === "string" ? body : JSON.stringify(body);
    return Promise.resolve(new Response(text, { status, headers: { "Content-Type": type } }));
  });
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}

function renderProof() {
  return render(
    <MemoryRouter initialEntries={["/workbench/proof"]}>
      <App />
    </MemoryRouter>,
  );
}

const MAIN_TABLE = { name: /Each runnable analysis/ };

/** The table row for a pathway, by its name. */
async function rowFor(model: string, method: string, metric: string) {
  const p = RUN.pathways.find((x) => x.pathway.model === model && x.pathway.method === method && x.pathway.metric === metric);
  if (!p) throw new Error("no such pathway in the fixture");
  const table = await screen.findByRole("table", MAIN_TABLE);
  const header = within(table)
    .getAllByRole("rowheader")
    .find((h) => h.textContent.startsWith(pathwayShort(p.pathway)) && h.textContent.includes(method === "IV" ? "Inverse" : method === "MH" ? "Mantel" : "Peto"));
  if (!header) throw new Error("no row");
  return within(header.closest("tr") as HTMLElement);
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Proof", PAGE, () => {
  it("sits under the Workbench", async () => {
    serve(RUN);
    renderProof();
    const inside = screen.getByRole("navigation", { name: "Workbench" });
    expect(within(inside).getByRole("link", { name: "Proof: how each analysis is checked" })).toHaveClass("active");
    expect(await screen.findByRole("heading", { name: /runnable analyses pass/ })).toBeInTheDocument();
  });

  it("says all pass, with the run's date and versions, when every check passes", async () => {
    serve(RUN);
    renderProof();
    expect(await screen.findByRole("heading", { name: "All 54 runnable analyses pass" })).toHaveClass("pf-pass");
    expect(screen.getByText("Checked on 1 December 2026, with R 4.5.3 and metafor 5.0.1.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /The test code/ })).toHaveAttribute(
      "href",
      `https://github.com/fyralex/meta-analysis-atlas/blob/${String(RUN.run.commit)}/backend/tests/test_validation.py`,
    );
  });

  it("has a row for each runnable analysis, with our value and the published one or 'none printed'", async () => {
    serve(RUN);
    renderProof();
    const table = await screen.findByRole("table", MAIN_TABLE);
    expect(within(table).getAllByRole("rowheader")).toHaveLength(RUNNABLE.length);
    // metafor's rma.uni reference page: random-effects log risk ratio on dat.bcg
    const rr = await rowFor("Random effects", "IV", "RR");
    expect(rr.getAllByRole("cell").map((c) => c.textContent)).toEqual(["−0.7145", "−0.7145", "Pass", "Pass · 2 data sets", "Pass"]);
    const or = await rowFor("Common effect", "IV", "OR");
    expect(or.getAllByRole("cell").map((c) => c.textContent)).toEqual([
      "−0.4361",
      "none printed",
      "Not available",
      "Pass · 2 data sets",
      "Pass",
    ]);
    // a continuous pathway (#198): checked by hand on the stroke-unit trials only, published on Normand's and Curtis's
    const rom = await rowFor("Random effects", "IV", "ROM");
    expect(rom.getAllByRole("cell").slice(2).map((c) => c.textContent)).toEqual(["Pass · 2 data sets", "Pass", "Pass"]);
    expect(screen.queryByRole("heading", { name: "Checks that don't pass" })).not.toBeInTheDocument();
  });

  it("names the precomputed analyses apart from the arm-level ones, and each row's data set (#199)", async () => {
    serve(RUN);
    renderProof();
    const table = await screen.findByRole("table", MAIN_TABLE);
    // the rows don't share one data set, so the heading names none and each row names its own
    expect(screen.getByRole("heading", { name: "Every analysis" })).toBeInTheDocument();
    const names = within(table).getAllByRole("rowheader").map((h) => h.textContent);
    expect(new Set(names).size).toBe(names.length);
    const hr = names.filter((n) => n.startsWith("Hazard ratio from precomputed estimates, common effect"));
    expect(hr).toEqual([
      "Hazard ratio from precomputed estimates, common effectInverse variance · rma.uniOn the purine analogue trials, " +
        "log hazard ratios (Steurer et al. 2006)Estimates as ratios: the source prints only the ratio",
    ]);
    // Steurer's published values are on the data its other checks use, so they sit in the table, not below it; the
    // page prints the hazard ratio only, so both estimates are ratios, never a log ratio beside a ratio
    const row = within(within(table).getAllByRole("rowheader").find((h) => h.textContent === hr[0])?.closest("tr") as HTMLElement);
    expect(row.getAllByRole("cell").map((c) => c.textContent)).toEqual(["0.8865", "0.8900", "Pass", "Pass", "Pass"]);
    expect(rows(RUN).filter((r) => r.asRatio).map((r) => r.pathway.metric)).toEqual(["HR"]);
  });

  it("lists the published checks on Yusuf table 6, Rothman Table 15-1 and Curtis's data under their pathways", async () => {
    serve(RUN);
    renderProof();
    // Peto: the rma.peto page on the BCG trials, and Yusuf table 6
    const peto = await rowFor("Common effect", "PETO", "PETO");
    expect(peto.getAllByRole("cell")[2]?.textContent).toBe("Pass · 2 data sets");
    // MH RD: no published value on the BCG trials, its only one is Rothman's
    const rd = await rowFor("Common effect", "MH", "RD");
    expect(rd.getAllByRole("cell").slice(1, 3).map((c) => c.textContent)).toEqual(["none printed", "Pass · other data"]);

    const other = screen.getByRole("table", { name: "Published values on other data" });
    const lines = within(other)
      .getAllByRole("row")
      .slice(1)
      .map((r) => within(r).getAllByRole("cell").map((c) => c.textContent));
    expect(lines).toEqual([
      ["tolbutamide trial by age (Rothman et al. 2008, Table 15-1)", "90%", "0.2818", "0.28", "Pass"],
      ["tolbutamide trial by age (Rothman et al. 2008, Table 15-1)", "90%", "0.0349", "0.035", "Pass"],
      ["beta-blocker trials (Yusuf et al. 1985, table 6)", "95%", "−0.0692", "−0.0692", "Pass"],
      CURTIS_LINE,
      // the precomputed pathways' Casebook examples (#199), whose R-code and by-hand checks run on other data
      ["brain-image experiments, mean differences (Michael et al. 2013)", "95%", "0.0674", "0.07", "Pass"],
      ["writing-to-learn studies, Hedges' g (Bangert-Drowns et al. 2004)", "95%", "0.2219", "0.2219", "Pass"],
      ["warfarin trials, log rate ratios (Hart et al. 1999)", "95%", "−1.0168", "−1.0168", "Pass"],
      ["warfarin trials, rate differences (Hart et al. 1999)", "95%", "−0.0339", "−0.0339", "Pass"],
    ]);
    expect(publishedElsewhere(RUN).map((r) => r.pathway.metric)).toEqual(["RR", "RD", "PETO", "ROM", "MD", "SMD_G", "IRR", "IRD"]);
  });

  it("shows a published check on other data that didn't run as missing, never a pass", async () => {
    const run = copy();
    const rd = run.pathways.find((p) => p.pathway.method === "MH" && p.pathway.metric === "RD");
    const rothman = rd?.checks.find((c) => c.dataset === "rothman2008");
    if (!rd || !rothman) throw new Error("fixture changed");
    rothman.outcome = "missing";
    rothman.values = [];
    rothman.level = null;
    rd.status = "not passed";
    serve(run);
    renderProof();
    expect(await screen.findByRole("heading", { name: "53 of 54 runnable analyses pass" })).toBeInTheDocument();
    const row = await rowFor("Common effect", "MH", "RD");
    expect(row.getAllByRole("cell")[2]?.textContent).toBe("Fails · other data");
    const other = screen.getByRole("table", { name: "Published values on other data" });
    const line = within(other).getAllByRole("row")[2];
    if (!line) throw new Error("no row");
    expect(within(line).getAllByRole("cell").map((c) => c.textContent)).toEqual([
      "tolbutamide trial by age (Rothman et al. 2008, Table 15-1)",
      "not recorded",
      "none recorded",
      "none printed",
      "Fails",
    ]);
    expect(screen.getByText(/Published values, on the tolbutamide trial/)).toBeInTheDocument();
    expect(screen.getByText(/the test didn't run/)).toBeInTheDocument();
  });

  it("explains the three kinds of check with the file's tolerances", async () => {
    serve(RUN);
    renderProof();
    expect(await screen.findByText("How close: within half a unit in the last printed place.")).toBeInTheDocument();
    expect(screen.getAllByText("How close: relative difference under 1e-10 (absolute 1e-12 near zero).")).toHaveLength(2);
  });

  it("says what the checks don't cover, from the file", async () => {
    serve(RUN);
    renderProof();
    const fold = (await screen.findByText("What these checks don't cover")).closest("details") as HTMLElement;
    expect(fold).toHaveTextContent("Published values exist for 13 of the 54 analyses; the other 41 are checked against metafor only.");
    expect(fold).toHaveTextContent(
      "The checks use the BCG vaccine trials, the BCG vaccine trials plus one study with no events in either group, the tolbutamide trial by age (Rothman et al. 2008, Table 15-1), the beta-blocker trials (Yusuf et al. 1985, table 6), " +
        "the stroke-unit trials and length of stay (Normand 1999), the experiments on elevated CO2 and woody plant mass " +
        "(Hedges, Gurevitch & Curtis 1999), the brain-image experiments, mean differences (Michael et al. 2013), " +
        "the writing-to-learn studies, Hedges' g (Bangert-Drowns et al. 2004), the warfarin trials, strokes per " +
        "person-year (Hart et al. 1999), as escalc() estimates, the warfarin trials, log rate ratios (Hart et al. 1999), " +
        "the warfarin trials, rate differences (Hart et al. 1999) and the purine analogue trials, log hazard ratios " +
        "(Steurer et al. 2006).",
    );
  });

  it("shows a failing check as failing, with the value that differs", async () => {
    const run = copy();
    const target = run.pathways.find((p) => p.pathway.method === "MH" && p.pathway.metric === "OR");
    const check = target?.checks.find((c) => c.kind === "published");
    if (!target || !check?.values[0]) throw new Error("fixture changed");
    check.outcome = "failed";
    check.values[0].passed = false;
    check.values[0].ours = -0.4;
    target.status = "failed";
    run.passed = 53;
    serve(run);
    renderProof();
    expect(await screen.findByRole("heading", { name: "53 of 54 runnable analyses pass" })).toHaveClass("pf-fail");
    const mh = await rowFor("Common effect", "MH", "OR");
    expect(mh.getByText("Fails")).toHaveClass("pf-fail");
    expect(screen.getByRole("heading", { name: "Checks that don't pass" })).toBeInTheDocument();
    expect(screen.getByText(/a value differs by more than the tolerance/)).toBeInTheDocument();
    expect(screen.getByText(/ours -0\.4, compared with/)).toBeInTheDocument();
  });

  it("never counts a test that didn't run, or compared nothing, as a pass", async () => {
    const run = copy();
    const [first, second] = run.pathways;
    const missing = first?.checks.find((c) => c.kind === "r_code");
    const empty = second?.checks.find((c) => c.kind === "r_code");
    if (!missing || !empty) throw new Error("fixture changed");
    missing.outcome = "missing";
    missing.values = [];
    empty.values = []; // the file still says "passed": the page doesn't take its word for it
    expect(checkPassed(empty)).toBe(false);
    expect(rows(run).filter((r) => r.passed)).toHaveLength(52);
    serve(run);
    renderProof();
    expect(await screen.findByRole("heading", { name: "52 of 54 runnable analyses pass" })).toBeInTheDocument();
    expect(screen.getByText(/the test didn't run/)).toBeInTheDocument();
    expect(screen.getByText(/it compared no values/)).toBeInTheDocument();
  });

  it("says when the versions weren't recorded, or the run had uncommitted changes", async () => {
    const run = copy();
    run.run.r = null;
    run.run.uncommitted_changes = true;
    serve(run);
    renderProof();
    expect(await screen.findByText(/the R and metafor versions weren't recorded/)).toBeInTheDocument();
    expect(screen.getByText(/it isn't a release's run/)).toBeInTheDocument();
  });

  it("says plainly when there is no results file", async () => {
    serve({ detail: "Not Found" }, 404);
    renderProof();
    expect(await screen.findByRole("heading", { name: "No results file here" })).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("treats a page that isn't a results file as no file (a dev server's fallback page)", async () => {
    serve("<!doctype html><html></html>", 200, "text/html");
    expect(await loadProof()).toBeNull();
    serve({ version: 2, pathways: [] });
    expect(await loadProof()).toBeNull();
    // a damaged check, deep in the file
    const damaged = copy() as unknown as { pathways: { checks: { values: unknown }[] }[] };
    const check = damaged.pathways[0]?.checks[0];
    if (!check) throw new Error("fixture changed");
    check.values = "not a list";
    serve(damaged);
    expect(await loadProof()).toBeNull();
    serve(RUN);
    // compared after the same JSON round trip the fetch makes: Michael's printed lower limit, -0.00, comes back as 0
    expect(await loadProof()).toEqual(JSON.parse(JSON.stringify(RUN)));
    vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new TypeError("Failed to fetch"))));
    expect(await loadProof()).toBeNull();
  });
});
