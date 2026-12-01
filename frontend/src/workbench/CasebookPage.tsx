// Casebook (#166), as in the approved mock-up (#150): the published example datasets, each with its source, the
// analyses it runs with and where its published values are printed; one click opens an analysis on it in the
// Workbench, and its data sit behind a fold with a CSV download. The backend says what each example is and which
// runnable pathways it fits (GET /api/v1/examples); the page shows what it says.
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { api, ApiError } from "../api/client";
import type { Example, PathwayRef } from "../types/api";
import { openHref, pathwayTitle, PRECOMPUTED, publishedFor, RUNNABLE, TIERS } from "./pathway";
import { NeedsServer } from "./WorkbenchPage";

type State =
  | { state: "loading" }
  | { state: "down" }
  | { state: "failed"; message: string }
  | { state: "ready"; examples: Example[] };

export function CasebookPage() {
  const [state, setState] = useState<State>({ state: "loading" });

  useEffect(() => {
    let live = true;
    const gone = () => !live;
    void (async () => {
      // as in the Workbench: no answer from /health means there is no backend here, as on GitHub Pages
      try {
        await api.health();
      } catch {
        if (!gone()) setState({ state: "down" });
        return;
      }
      try {
        const listed = await api.examples();
        // each example in full: its description, where its data and published values come from, and its rows
        const examples = await Promise.all(listed.examples.map((e) => api.example(e.id)));
        if (!gone()) setState({ state: "ready", examples });
      } catch (error) {
        if (!gone())
          setState({ state: "failed", message: error instanceof ApiError ? error.message : "The examples could not be read." });
      }
    })();
    return () => {
      live = false;
    };
  }, []);

  return (
    <>
      <p className="lead">
        Published datasets you can run in one click. Each one is also a test: the app&apos;s results on it are checked
        against the published values and against metafor (see <Link to="/workbench/proof">Proof</Link>).
      </p>
      {state.state === "loading" && (
        <p className="muted" role="status">
          Reaching the server…
        </p>
      )}
      {state.state === "down" && <NeedsServer />}
      {state.state === "failed" && (
        <p className="note" role="alert">
          {state.message}
        </p>
      )}
      {state.state === "ready" && (
        <>
          <p className="cb-count">
            <strong>{examplesCount(state.examples.length)}</strong> so far. More come as more analyses become runnable.
          </p>
          {state.examples.map((e) => (
            <ExampleCard key={e.id} example={e} />
          ))}
        </>
      )}
    </>
  );
}

const examplesCount = (n: number) => `${String(n)} ${n === 1 ? "example" : "examples"}`;

/** A study's value as text: the examples hold names and counts. */
const cell = (value: unknown): string =>
  typeof value === "string" || typeof value === "number" ? String(value) : "";

const same = (a: PathwayRef, b: PathwayRef) => TIERS.every((t) => a[t] === b[t]);

/** The pathway to offer first: the first with published values, else the first it runs with. */
function firstChoice(example: Example): number {
  return Math.max(example.runs_with.findIndex((p) => publishedFor(example, p) !== undefined), 0);
}

/**
 * The runnable analyses an example is counted against, and how to name them. An example's table fits one datatype
 * and one outcome (#198), and a table of precomputed estimates holds one metric too (#199), so the BCG trials read
 * "All 12" of the arm-level binary analyses rather than "12 of 20", and a table of hazard ratios "Both".
 */
function countedAgainst(example: Example): { alike: readonly PathwayRef[]; forAlike: string } {
  const first = example.runs_with[0];
  if (!first) return { alike: [], forAlike: "runnable analyses" };
  const precomputed = first.datatype === PRECOMPUTED;
  const alike = RUNNABLE.filter(
    (r) =>
      r.framework === first.framework &&
      r.group === first.group &&
      r.datatype === first.datatype &&
      r.outcome === first.outcome &&
      (!precomputed || r.metric === first.metric),
  );
  const forAlike = precomputed
    ? "runnable analyses for precomputed estimates of this metric"
    : `runnable analyses for a ${first.outcome.toLowerCase()} outcome from ${first.datatype.toLowerCase()}`;
  return { alike, forAlike };
}

function ExampleCard({ example }: { example: Example }) {
  const [chosen, setChosen] = useState(() => firstChoice(example));
  const pathway = example.runs_with[chosen];
  const heading = `cb-${example.id}`;
  const { alike, forAlike } = countedAgainst(example);
  const all = alike.length > 0 && alike.every((r) => example.runs_with.some((p) => same(p, r)));
  const columns = example.studies.length > 0 ? Object.keys(example.studies[0] ?? {}) : [];
  return (
    <article aria-labelledby={heading} className="panel cb-example">
      <h2 id={heading}>{example.title}</h2>
      <p className="muted cb-summary">{example.summary}</p>
      <p className="cb-description">{example.description}</p>

      <dl className="cb-facts">
        <dt>Source</dt>
        <dd>
          <a href={example.source.url}>{example.source.citation}</a>
        </dd>
        <dt>Data from</dt>
        <dd>
          <a href={example.data_from.url}>{example.data_from.citation}</a>
        </dd>
        <dt>Published values</dt>
        <dd>
          {example.published.length === 0 ? (
            "None yet: this example is checked against metafor run directly."
          ) : (
            <ul className="cb-list">
              {example.published.map((p) => (
                <li key={`${p.pathway.model}|${p.pathway.method}|${p.pathway.metric}`}>
                  <a href={p.url}>{p.where}</a>
                </li>
              ))}
            </ul>
          )}
        </dd>
        <dt>Runs with</dt>
        <dd>
          {all
            ? `${alike.length === 2 ? "Both" : `All ${String(alike.length)}`} ${forAlike}`
            : `${String(example.runs_with.length)} of the ${String(alike.length)} ${forAlike}`}
        </dd>
      </dl>

      {pathway && (
        <div className="cb-actions">
          <label className="cb-choose">
            Analysis to run
            <select value={chosen} onChange={(e) => { setChosen(Number(e.currentTarget.value)); }}>
              {example.runs_with.map((p, i) => (
                <option key={TIERS.map((t) => p[t]).join("|")} value={i}>
                  {pathwayTitle(p)}
                </option>
              ))}
            </select>
          </label>
          <Link className="button button-primary" to={openHref(example, pathway)}>
            Open in Workbench
          </Link>
          <Link to="/workbench/proof">See its checks in Proof</Link>
        </div>
      )}

      <details className="about cb-data">
        <summary>
          The data, {String(example.studies.length)} {example.studies.length === 1 ? "row" : "rows"}
        </summary>
        <div className="table-wrap">
          <table className="wb-table">
            <caption className="sr-only">The {example.title} as the Workbench reads them</caption>
            <thead>
              <tr>
                {columns.map((c) => (
                  <th key={c} scope="col" className={c === "study" ? undefined : "num"}>
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {example.studies.map((row, i) => (
                <tr key={i}>
                  {columns.map((c) => (
                    <td key={c} className={c === "study" ? undefined : "num"}>
                      {cell(row[c])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p>
          <a href={api.exampleCsvUrl(example.id)} download>
            Download it as CSV
          </a>
        </p>
      </details>
    </article>
  );
}
