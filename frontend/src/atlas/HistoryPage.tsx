// Map history (#192), as in the approved mock-up: a tab under the Atlas, "How the map changed". Every release since
// the first, newest first, then each pull request that changed the map, with what it did to the pathways. The data
// come from git history (scripts/map_history.py); where the file isn't there, the page says so.
import { useEffect, useState } from "react";
import { map } from "../map";
import { STATUS_TEXT } from "../status";
import { STATUSES } from "../types/map";
import { nodeLabel, type Tier } from "./filter";
import {
  changelogAnchor,
  effectText,
  issueRuns,
  loadHistory,
  moves,
  netText,
  pathwayCount,
  sharedStart,
  type Change,
  type Diff,
  type History,
  type Pathway,
  type Release,
} from "./history";
import { AtlasNav } from "./AtlasNav";

const REPO = "https://github.com/fyralex/meta-analysis-atlas";

type State = { state: "loading" } | { state: "absent" } | { state: "ready"; history: History };

export function HistoryPage() {
  const [state, setState] = useState<State>({ state: "loading" });
  useEffect(() => {
    let live = true;
    void loadHistory().then((history) => {
      if (live) setState(history ? { state: "ready", history } : { state: "absent" });
    });
    return () => {
      live = false;
    };
  }, []);

  return (
    <section className="page atlas-history">
      <h1>Atlas</h1>
      <AtlasNav />
      <p className="lead">
        Since the first release, the map has changed only through pull requests, each with its reason and sources.
        This page lists every one of those changes, newest first, and what it did to the pathways.
      </p>
      {state.state === "loading" && (
        <p className="muted" role="status">
          Reading the history…
        </p>
      )}
      {state.state === "absent" && <Absent />}
      {state.state === "ready" && <Releases history={state.history} />}
    </section>
  );
}

function Absent() {
  return (
    <div className="panel" role="status">
      <h2>No history file here</h2>
      <p>
        This copy of the app has no record of how the map changed. The changes themselves are in the{" "}
        <a href={`${REPO}/blob/main/CHANGELOG.md`}>changelog on GitHub</a>.
      </p>
      <p className="muted">
        Running the app yourself? <code>python3 scripts/map_history.py</code> writes the file from the project&apos;s
        git history.
      </p>
    </div>
  );
}

const LONG = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
const SHORT = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });

function dateText(iso: string, format: Intl.DateTimeFormat): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : format.format(d);
}

// R package and function names keep their own spelling at the start of a title ("gemtc networks take ...")
const AS_WRITTEN = /^(gemtc|metafor|multinma|netmeta|bayesmeta|escalc|rma[.\w]*)\b/;
const sentence = (s: string) => (AS_WRITTEN.test(s) ? s : s.charAt(0).toUpperCase() + s.slice(1));

function Releases({ history }: { history: History }) {
  const { releases } = history;
  return (
    <>
      <Today releases={releases} />
      {releases.map((r, i) => (
        <ReleaseSection
          key={r.tag ?? "unreleased"}
          release={r}
          previous={releases[i + 1]?.tag ?? null}
          tiers={history.tiers}
        />
      ))}
      <p className="muted mh-footnote">
        Worked out from the project&apos;s history at each release: the pathway list before and after every merged
        pull request. A release&apos;s line is its net change from the release before, so a pathway added and then
        confirmed within one release counts there as added, not as moved.
      </p>
    </>
  );
}

/** The pathways now, by status, beside the first release's. */
function Today({ releases }: { releases: Release[] }) {
  const latest = releases[0];
  const first = releases.at(-1);
  if (latest === undefined || first === undefined) return null;
  const now = latest.counts_after;
  const firstName = first.tag ?? "Before";
  return (
    <section aria-labelledby="mh-now" className="panel">
      <h2 id="mh-now">{String(now.all)} pathways today</h2>
      {first.tag && (
        <p className="muted">
          Compared with the first release, {first.tag}
          {first.date ? ` on ${dateText(first.date, LONG)}` : ""}.
        </p>
      )}
      <div className="table-wrap">
        <table className="wb-table mh-today">
          <caption className="sr-only">Pathways by status, at the first release and today</caption>
          <thead>
            <tr>
              <th scope="col">Status</th>
              <th scope="col" className="num">
                {firstName}
              </th>
              <th scope="col" className="num">
                Today
              </th>
              <th scope="col">What it means</th>
            </tr>
          </thead>
          <tbody>
            {STATUSES.map((s) => (
              <tr key={s}>
                <th scope="row">{STATUS_TEXT[s].name}</th>
                <td className="num">{String(first.counts_after[s])}</td>
                <td className="num mh-strong">{String(now[s])}</td>
                <td className="muted">{sentence(STATUS_TEXT[s].meaning)}</td>
              </tr>
            ))}
            <tr>
              <th scope="row">All</th>
              <td className="num">{String(first.counts_after.all)}</td>
              <td className="num mh-strong">{String(now.all)}</td>
              <td />
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  );
}

function ReleaseSection({ release, previous, tiers }: { release: Release; previous: string | null; tiers: string[] }) {
  const id = `mh-${release.tag ?? "unreleased"}`.replace(/\./g, "-");
  const withPathways = release.changes.filter((c) => c.diff !== null);
  const wordingOnly = release.changes.filter((c) => c.diff === null);
  const first = release.counts_before === null;
  return (
    <section aria-labelledby={id} className="mh-release">
      <h2 id={id}>
        {release.tag
          ? `${release.tag}${release.date ? ` · ${dateText(release.date, LONG)}` : ""}`
          : "Not yet released"}
      </h2>
      <p className="muted">
        {release.tag ? (
          <>
            {release.summary ? `${release.summary} ` : ""}
            <a href={`${REPO}/blob/main/CHANGELOG.md#${changelogAnchor(release.tag, release.date)}`}>Release notes</a>
          </>
        ) : (
          `Merged since ${previous ?? "the start"}`
        )}
      </p>
      <p className="mh-net">
        {first ? <FirstCounts release={release} /> : <strong>{netText(release)}</strong>}
      </p>
      {release.changes.length > 0 && (
        <div className="mh-changes">
          {withPathways.map((c) => (
            <ChangeRow key={c.commit} change={c} tiers={tiers} />
          ))}
          {wordingOnly.length > 0 && (
            <details className="mh-wording">
              <summary>
                {String(wordingOnly.length)} {withPathways.length > 0 ? "more " : ""}
                {wordingOnly.length === 1 ? "change" : "changes"} to wording, cards or rules, with no pathway changed
              </summary>
              <ul>
                {wordingOnly.map((c) => (
                  <li key={c.commit}>
                    {sentence(c.title)} · <Refs change={c} />
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </section>
  );
}

const LIST = new Intl.ListFormat("en-GB", { type: "conjunction" });

/** "564 pathways: 404 planned, 61 specified and 99 to check", for the first release. */
function FirstCounts({ release }: { release: Release }) {
  const c = release.counts_after;
  const parts = STATUSES.filter((s) => c[s] > 0).map((s) => `${String(c[s])} ${STATUS_TEXT[s].name.toLowerCase()}`);
  return (
    <>
      <strong>{String(c.all)} pathways</strong>
      {parts.length > 0 ? `: ${LIST.format(parts)}.` : "."}
    </>
  );
}

/** "PR #155 · issue #149 · 20 Nov 2026" */
function Refs({ change, withDate = false }: { change: Change; withDate?: boolean }) {
  const runs = issueRuns(change.issues);
  return (
    <>
      {change.pr !== null ? (
        <a href={`${REPO}/pull/${String(change.pr)}`}>PR #{String(change.pr)}</a>
      ) : (
        <a href={`${REPO}/commit/${change.commit}`}>commit {change.commit.slice(0, 7)}</a>
      )}
      {runs.length > 0 && (
        <>
          {" · "}
          {change.issues.length === 1 ? "issue " : "issues "}
          {runs.map(([a, b], i) => (
            <span key={a}>
              {i > 0 && ", "}
              <IssueLink n={a} />
              {b !== a && (
                <>
                  {" to "}
                  <IssueLink n={b} />
                </>
              )}
            </span>
          ))}
        </>
      )}
      {withDate && ` · ${dateText(change.date, SHORT)}`}
    </>
  );
}

const IssueLink = ({ n }: { n: number }) => <a href={`${REPO}/issues/${String(n)}`}>#{String(n)}</a>;

function ChangeRow({ change, tiers }: { change: Change; tiers: string[] }) {
  const d = change.diff as Diff;
  const n = pathwayCount(d);
  return (
    <div className="mh-change">
      <div>
        <div className="mh-title">{sentence(change.title)}</div>
        <div className="muted mh-refs">
          <Refs change={change} withDate />
        </div>
      </div>
      <div className="mh-effect">{effectText(d)}</div>
      {n > 0 && (
        <details className="mh-pathways">
          <summary>Show the {n === 1 ? "pathway" : `${String(n)} pathways`}</summary>
          <PathwayLists diff={d} tiers={tiers} />
        </details>
      )}
    </div>
  );
}

/**
 * A tier's value in words, from today's map. A method or metric that has since left the map keeps its key (for
 * example "GLMM-UM.FS"), which is how the lock file named it at the time.
 */
function tierLabel(tier: string, value: string): string {
  // "1. Interventional (effect of an intervention)" -> "Interventional"
  if (tier === "framework") return value.replace(/^\d+\.\s*/, "").replace(/\s*\([^)]*\)$/, "");
  return nodeLabel(map, tier as Tier, value);
}

function label(tiers: string[], p: Pathway, from = 0): string {
  return p
    .slice(from)
    .map((v, i) => tierLabel(tiers[from + i] ?? "", v))
    .join(" · ");
}

function PathwayLists({ diff, tiers }: { diff: Diff; tiers: string[] }) {
  const mixedMoves = moves(diff).length > 1;
  const lower = (s: keyof typeof STATUS_TEXT) => STATUS_TEXT[s].name.toLowerCase();
  type Group = { name: string; pathways: Pathway[]; items: (start: number) => string[] };
  const all: Group[] = [
    { name: "Removed", pathways: diff.removed, items: (s) => diff.removed.map((p) => label(tiers, p, s)) },
    { name: "Added", pathways: diff.added, items: (s) => diff.added.map((p) => label(tiers, p, s)) },
    {
      name: "Renamed",
      pathways: diff.renamed.flatMap((r) => [r.before, r.after]),
      items: (s) => diff.renamed.map((r) => `${label(tiers, r.before, s)} → ${label(tiers, r.after, s)}`),
    },
    {
      name: "Status moved",
      pathways: diff.moved.map((m) => m.pathway),
      items: (s) =>
        diff.moved.map(
          (m) => `${label(tiers, m.pathway, s)}${mixedMoves ? ` (${lower(m.before)} → ${lower(m.after)})` : ""}`,
        ),
    },
  ];
  const groups = all.filter((g) => g.pathways.length > 0);
  return (
    <>
      {groups.map((g) => {
        const start = sharedStart(g.pathways);
        return (
          <div key={g.name} className="mh-group">
            {groups.length > 1 && <h3>{g.name}</h3>}
            {start > 0 && <p className="muted">{label(tiers, (g.pathways[0] ?? []).slice(0, start))}, then:</p>}
            <ul className="mh-list">
              {g.items(start).map((text, i) => (
                <li key={`${String(i)}-${text}`}>{text}</li>
              ))}
            </ul>
          </div>
        );
      })}
    </>
  );
}
