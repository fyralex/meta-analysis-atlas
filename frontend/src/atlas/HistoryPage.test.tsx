import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import recorded from "./fixtures/map-history.json";
import {
  changelogAnchor,
  effectText,
  HISTORY_URL,
  isHistory,
  issueRuns,
  loadHistory,
  netText,
  sharedStart,
  type History,
  type Release,
} from "./history";

// Map history (#192), on the file scripts/map_history.py wrote from this repository on 2026-11-30 (main at #193):
// v0.1.0 to v0.1.2, and #155, #188 and #190 not yet released. The counts are the ones on the approved mock-up.

const PAGE = { timeout: 15_000 };
const HISTORY = recorded as History;
const copy = (): History => structuredClone(HISTORY);

function release(tag: string | null): Release {
  const r = HISTORY.releases.find((x) => x.tag === tag);
  if (!r) throw new Error(`no release ${String(tag)} in the fixture`);
  return r;
}

function serve(body: unknown, status = 200) {
  const fetcher = vi.fn((input: string) => {
    if (input !== HISTORY_URL) return Promise.reject(new TypeError("Failed to fetch"));
    const text = typeof body === "string" ? body : JSON.stringify(body);
    return Promise.resolve(new Response(text, { status, headers: { "Content-Type": "application/json" } }));
  });
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}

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

describe("the history data", () => {
  it("accepts the file the script writes, and nothing else", () => {
    expect(isHistory(HISTORY)).toBe(true);
    expect(isHistory({ ...copy(), releases: [] })).toBe(false);
    const broken = copy();
    (broken.releases[0] as unknown as Record<string, unknown>).counts_after = { all: 1 };
    expect(isHistory(broken)).toBe(false);
    expect(isHistory("not json")).toBe(false);
  });

  it("returns null when there is no file, or the server answers with a page", async () => {
    serve("not found", 404);
    expect(await loadHistory()).toBeNull();
    serve("<!doctype html><title>app</title>");
    expect(await loadHistory()).toBeNull();
    serve(HISTORY);
    expect(await loadHistory()).toEqual(HISTORY);
  });

  it("says what each pull request did, as the mock-up does", () => {
    const effect = (pr: number) => {
      const c = HISTORY.releases.flatMap((r) => r.changes).find((x) => x.pr === pr);
      if (!c?.diff) throw new Error(`no pathway change for #${String(pr)}`);
      return effectText(c.diff);
    };
    expect(effect(155)).toBe("12 planned → runnable");
    expect(effect(118)).toBe("16 removed · 8 to check → planned");
    expect(effect(130)).toBe("6 removed · 3 added · 3 to check → planned");
    expect(effect(116)).toBe("15 renamed");
    expect(effect(109)).toBe('"new" badge off 226');
    expect(effect(110)).toBe('2 to check → specified · "new" badge off 2');
  });

  it("sums up each release's net change from the counts", () => {
    expect(netText(release(null))).toBe("540 pathways, unchanged in number · 12 became runnable");
    expect(netText(release("v0.1.2"))).toBe(
      '564 → 540 pathways · 45 removed, 21 added (15 of each are renamed) · 89 fewer to check · the "new" badge on 350 → 3',
    );
    expect(netText(release("v0.1.1"))).toBe("564 pathways, none changed");
    expect(netText(release("v0.1.0"))).toBe("564 pathways");
  });

  it("shortens runs of issues, finds the tiers a list shares, and anchors the changelog", () => {
    expect(issueRuns([108, 16, 17, 18, 19])).toEqual([
      [16, 19],
      [108, 108],
    ]);
    expect(issueRuns([21, 22])).toEqual([
      [21, 21],
      [22, 22],
    ]);
    expect(sharedStart([["a", "b", "c"], ["a", "b", "d"]])).toBe(2);
    expect(sharedStart([["a", "b"], ["a", "b"]])).toBe(1);
    expect(sharedStart([["a", "b"]])).toBe(0);
    expect(changelogAnchor("v0.1.2", "2026-11-19")).toBe("012-2026-11-19");
  });
});

describe("the Map history page", () => {
  it("sits under the Atlas as a tab, and the top bar keeps four apps", async () => {
    serve(HISTORY);
    renderAt("/atlas/history");
    expect(screen.getByRole("heading", { level: 1, name: "Atlas" })).toBeInTheDocument();
    const tabs = screen.getByRole("navigation", { name: "Atlas" });
    expect(within(tabs).getByRole("link", { name: "How the map changed" })).toHaveClass("active");
    expect(within(tabs).getByRole("link", { name: "The map" })).toHaveAttribute("href", "/atlas");
    const apps = screen.getByRole("navigation", { name: "Apps" });
    expect(within(apps).getAllByRole("link")).toHaveLength(4);
    expect(within(apps).getByRole("link", { name: "Atlas" })).toHaveClass("active");
    await screen.findByRole("heading", { name: "540 pathways today" }, PAGE);
  });

  it("shows today's counts beside the first release's, as the file gives them", async () => {
    serve(HISTORY);
    renderAt("/atlas/history");
    await screen.findByRole("heading", { name: "540 pathways today" }, PAGE);
    const table = screen.getByRole("table", { name: /Pathways by status/ });
    const cells = (name: string) =>
      within(within(table).getByRole("rowheader", { name }).closest("tr") as HTMLElement)
        .getAllByRole("cell")
        .slice(0, 2)
        .map((c) => c.textContent);
    const first = release("v0.1.0").counts_after;
    const now = release(null).counts_after;
    expect(cells("Runnable")).toEqual([String(first.runnable), String(now.runnable)]);
    expect(cells("Planned")).toEqual([String(first.planned), String(now.planned)]);
    expect(cells("Specified")).toEqual([String(first.specified), String(now.specified)]);
    expect(cells("To check")).toEqual([String(first.to_check), String(now.to_check)]);
    expect(cells("All")).toEqual(["564", "540"]);
    expect(screen.getByText(/Compared with the first release, v0\.1\.0 on 17 November 2026/)).toBeInTheDocument();
  });

  it("lists the releases newest first, each pull request with its links and its effect", async () => {
    serve(HISTORY);
    renderAt("/atlas/history");
    await screen.findByRole("heading", { name: "540 pathways today" }, PAGE);
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual([
      "540 pathways today",
      "Not yet released",
      "v0.1.2 · 19 November 2026",
      "v0.1.1 · 18 November 2026",
      "v0.1.0 · 17 November 2026",
    ]);
    const unreleased = screen.getByRole("region", { name: "Not yet released" });
    expect(within(unreleased).getByText("Merged since v0.1.2")).toBeInTheDocument();
    expect(within(unreleased).getByText("12 planned → runnable")).toBeInTheDocument();
    expect(within(unreleased).getByRole("link", { name: "PR #155" })).toHaveAttribute(
      "href",
      "https://github.com/fyralex/meta-analysis-atlas/pull/155",
    );
    expect(within(unreleased).getByRole("link", { name: "#149" })).toHaveAttribute(
      "href",
      "https://github.com/fyralex/meta-analysis-atlas/issues/149",
    );
    expect(within(unreleased).getByText("Show the 12 pathways")).toBeInTheDocument();
    expect(within(unreleased).getByText("Interventional · Two groups (pairwise) · Arm-level summary data · Binary, then:"))
      .toBeInTheDocument();
    expect(
      within(unreleased).getByText("2 more changes to wording, cards or rules, with no pathway changed"),
    ).toBeInTheDocument();

    const v012 = screen.getByRole("region", { name: "v0.1.2 · 19 November 2026" });
    expect(within(v012).getByRole("link", { name: "Release notes" })).toHaveAttribute(
      "href",
      "https://github.com/fyralex/meta-analysis-atlas/blob/main/CHANGELOG.md#012-2026-11-19",
    );
    expect(within(v012).getByText("6 more changes to wording, cards or rules, with no pathway changed")).toBeInTheDocument();
    // #109 closes #16 to #19 and #108
    expect(within(v012).getByRole("link", { name: "#16" })).toBeInTheDocument();
    expect(within(v012).getByRole("link", { name: "#19" })).toBeInTheDocument();
    expect(within(v012).queryByRole("link", { name: "#17" })).toBeNull();

    // a package's name keeps its spelling at the start of a title
    expect(within(v012).getByText("gemtc networks take only the measures its likelihoods give")).toBeInTheDocument();
    expect(within(v012).getByText("Confirm the prognosis framework from Riley 2019 and Debray 2017")).toBeInTheDocument();

    const v011 = screen.getByRole("region", { name: "v0.1.1 · 18 November 2026" });
    expect(within(v011).getByText("564 pathways, none changed")).toBeInTheDocument();
    expect(within(v011).getByText("4 changes to wording, cards or rules, with no pathway changed")).toBeInTheDocument();

    const v010 = screen.getByRole("region", { name: "v0.1.0 · 17 November 2026" });
    expect(v010).toHaveTextContent("564 pathways: 404 planned, 61 specified and 99 to check.");
  });

  it("says so when there is no history file", async () => {
    serve("not found", 404);
    renderAt("/atlas/history");
    expect(await screen.findByRole("heading", { name: "No history file here" }, PAGE)).toBeInTheDocument();
    expect(screen.getByText("python3 scripts/map_history.py")).toBeInTheDocument();
  });

  it("gives the map a tab of its own too", () => {
    renderAt("/atlas");
    const tabs = screen.getByRole("navigation", { name: "Atlas" });
    expect(within(tabs).getByRole("link", { name: "The map" })).toHaveClass("active");
    expect(within(tabs).getByRole("link", { name: "How the map changed" })).toHaveAttribute("href", "/atlas/history");
  });
});
