// Proof (#167), as in the approved mock-up (#150): every runnable analysis with the result of each of its checks,
// read from the validation run's results file (proof.json). Owner's decision on #150: the page shows the last
// release's run, with its date and the R and metafor versions; it never runs tests live. Where the file isn't
// there, the page says so rather than showing anything else.
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { nodeLabel } from "../atlas/filter";
import { map } from "../map";
import type { PathwayRef } from "../types/api";
import { num } from "./numbers";
import { pathwayShort, RUNNABLE } from "./pathway";
import {
  datasets,
  failures,
  loadProof,
  publishedElsewhere,
  rows,
  toleranceOf,
  type Kind,
  type Proof,
  type ProofCheck,
  type ElsewhereRow,
  type Row,
  type Verdict,
} from "./proof";

const REPO = "https://github.com/fyralex/meta-analysis-atlas";
const TESTS = "backend/tests/test_validation.py";

type State = { state: "loading" } | { state: "absent" } | { state: "ready"; proof: Proof };

export function ProofPage() {
  const [state, setState] = useState<State>({ state: "loading" });
  useEffect(() => {
    let live = true;
    void loadProof().then((proof) => {
      if (live) setState(proof ? { state: "ready", proof } : { state: "absent" });
    });
    return () => {
      live = false;
    };
  }, []);

  return (
    <>
      <p className="lead">
        An analysis can be run here only once it passes these checks. This page shows every check, with our value,
        the value it is compared with, and how close they must be.
      </p>
      {state.state === "loading" && (
        <p className="muted" role="status">
          Reading the results…
        </p>
      )}
      {state.state === "absent" && <Absent />}
      {state.state === "ready" && <Results proof={state.proof} />}
    </>
  );
}

function Absent() {
  return (
    <div className="panel" role="status">
      <h2>No results file here</h2>
      <p>
        This copy of the app has no results from the validation run, so it can&apos;t show which checks pass. The
        release&apos;s results are attached to each <a href={`${REPO}/releases`}>release on GitHub</a> as proof.json.
      </p>
      <p className="muted">
        Running the app yourself? <code>scripts/check.sh</code> runs the checks and writes the file.
      </p>
    </div>
  );
}

const DATE = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });

/** "30 November 2026", or the file's own text if it isn't a date. */
function dateText(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : DATE.format(d);
}

function runLine(proof: Proof): string {
  const { run } = proof;
  const versions =
    run.r && run.metafor ? `, with R ${run.r} and metafor ${run.metafor}` : " (the R and metafor versions weren't recorded)";
  return `Checked on ${dateText(run.date)}${versions}.`;
}

const count = (n: number, one: string, many: string) => `${String(n)} ${n === 1 ? one : many}`;

const LIST = new Intl.ListFormat("en-GB", { type: "conjunction" });

function Results({ proof }: { proof: Proof }) {
  const table = rows(proof);
  const passing = table.filter((r) => r.passed).length;
  const all = table.length > 0 && passing === table.length;
  const failed = failures(proof);
  const sets = datasets(proof);
  // the table names its data set in the heading when every analysis runs on one, and on each row otherwise
  const oneSet = new Set(table.map((r) => r.data)).size === 1 ? table[0]?.data : undefined;
  const withPublished = table.filter((r) => r.publishedCheck !== "none").length;
  const elsewhere = publishedElsewhere(proof);
  const testsAt = proof.run.commit ? `${REPO}/blob/${proof.run.commit}/${TESTS}` : `${REPO}/blob/main/${TESTS}`;

  return (
    <>
      <section aria-labelledby="pf-status" className="panel pf-status">
        <div>
          <h2 id="pf-status" className={all ? "pf-pass" : "pf-fail"}>
            {all ? <Tick /> : <Cross />}
            {all
              ? `All ${count(table.length, "runnable analysis passes", "runnable analyses pass")}`
              : `${String(passing)} of ${count(table.length, "runnable analysis passes", "runnable analyses pass")}`}
          </h2>
          <p className="muted">{runLine(proof)}</p>
          {proof.run.uncommitted_changes === true && (
            <p className="note">This run included changes that weren&apos;t committed: it isn&apos;t a release&apos;s run.</p>
          )}
          {table.length !== RUNNABLE.length && (
            <p className="note">
              The results file lists {count(table.length, "analysis", "analyses")}, but the map has{" "}
              {String(RUNNABLE.length)} runnable: the file is from an older run.
            </p>
          )}
        </div>
        <a href={testsAt}>
          The test code <span className="muted">(opens GitHub)</span>
        </a>
      </section>

      <section aria-labelledby="pf-kinds" className="pf-kinds-section">
        <h2 id="pf-kinds">Three kinds of check</h2>
        <div className="pf-kinds">
          <KindCard kind="published" proof={proof} title="Published values">
            Our result against the numbers metafor&apos;s documentation prints for the same data. They are rounded, so
            ours must agree to the last printed digit.
          </KindCard>
          <KindCard kind="by_hand" proof={proof} title="metafor called directly">
            Our result against metafor called by hand on the same data, without our code in between. It is the same
            computation, so they must agree almost exactly.
          </KindCard>
          <KindCard kind="r_code" proof={proof} title="The R code we show">
            Our result against the R code the Workbench gives you, run in R. So the code you copy gives what the page
            showed.
          </KindCard>
        </div>
      </section>

      <section aria-labelledby="pf-table" className="panel">
        <h2 id="pf-table">Every analysis{oneSet ? `, on the ${oneSet}` : ""}</h2>
        <p className="muted pf-scale">
          Estimates on the scale metafor reports: log scale for ratios.{" "}
          <Link to="/workbench/casebook">The data, in Casebook</Link>
        </p>
        <div className="table-wrap">
          <table className="wb-table pf-table">
            <caption className="sr-only">Each runnable analysis, its estimate and the result of each kind of check</caption>
            <thead>
              <tr>
                <th scope="col">Analysis</th>
                <th scope="col" className="num">
                  Our estimate
                </th>
                <th scope="col" className="num">
                  Published
                </th>
                <th scope="col">Published values</th>
                <th scope="col">metafor directly</th>
                <th scope="col">R code shown</th>
              </tr>
            </thead>
            <tbody>
              {table.map((r) => (
                <AnalysisRow key={keyOf(r.pathway)} row={r} showData={oneSet === undefined} />
              ))}
            </tbody>
          </table>
        </div>

        {elsewhere.length > 0 && <Elsewhere rows={elsewhere} />}

        {failed.length > 0 && (
          <>
            <h3>Checks that don&apos;t pass</h3>
            <ul className="pf-failures">
              {failed.map(({ pathway, check }) => (
                <li key={check.test}>
                  <Failure pathway={pathway} check={check} />
                </li>
              ))}
            </ul>
          </>
        )}

        <details className="about pf-limits">
          <summary>What these checks don&apos;t cover</summary>
          <ul>
            <li>
              Published values exist for {String(withPublished)} of the {count(table.length, "analysis", "analyses")};
              {withPublished < table.length
                ? ` the other ${String(table.length - withPublished)} are checked against metafor only.`
                : " every one is also checked against metafor."}
            </li>
            <li>
              The checks use {sets.length > 0 ? LIST.format(sets.map((s) => `the ${s.label}`)) : "no data set"}. Other
              data go through the same code, but have no published example yet.
            </li>
            <li>
              They check the arithmetic, not whether an analysis suits your question. For that, see the analysis&apos;s
              card in <Link to="/cards">Cards</Link>.
            </li>
          </ul>
        </details>
      </section>
    </>
  );
}

function KindCard({ kind, proof, title, children }: { kind: Kind; proof: Proof; title: string; children: string | string[] }) {
  const tolerance = toleranceOf(proof, kind);
  return (
    <div className="pf-kind">
      <strong>{title}</strong>
      <p>{children}</p>
      {tolerance && <p className="muted pf-tolerance">How close: {tolerance}.</p>}
    </div>
  );
}

const keyOf = (p: PathwayRef) => [p.datatype, p.outcome, p.model, p.method, p.metric].join("|");

const methodLine = (p: PathwayRef) => {
  const fn = map.methods[p.method]?.fn.replace(/^metafor::/, "").replace(/\(\)$/, "");
  return `${nodeLabel(map, "method", p.method)}${fn ? ` · ${fn}` : ""}`;
};

const ESTIMATE_PLACES = 4;
const value = (v: number | null) => (v === null ? "none recorded" : num(v, ESTIMATE_PLACES));

function AnalysisRow({ row, showData }: { row: Row; showData: boolean }) {
  return (
    <tr>
      <th scope="row" className="pf-name">
        {pathwayShort(row.pathway)}
        <span className="th-label">{methodLine(row.pathway)}</span>
        {showData && <span className="th-label">On the {row.data}</span>}
        {row.asRatio && <span className="th-label">Estimates as ratios: the source prints only the ratio</span>}
      </th>
      <td className="num">{value(row.ours)}</td>
      <td className={row.published === null ? "num muted" : "num"}>
        {row.published === null ? "none printed" : num(row.published, ESTIMATE_PLACES)}
      </td>
      <td>
        <VerdictText verdict={row.publishedCheck} none="Not available" detail={publishedDetail(row)} />
      </td>
      <td>
        <VerdictText
          verdict={row.byHand}
          none="Not checked"
          detail={row.byHandSets > 1 ? `${String(row.byHandSets)} data sets` : undefined}
        />
      </td>
      <td>
        <VerdictText verdict={row.rCode} none="Not checked" />
      </td>
    </tr>
  );
}

/** "2 data sets", or "other data" when the only published values are on another example (listed below the table). */
function publishedDetail(row: Row): string | undefined {
  if (row.publishedSets > 1) return `${String(row.publishedSets)} data sets`;
  if (row.publishedElsewhere) return "other data";
  return undefined;
}

/** A published value as the file gives it (its source rounds it), with a true minus sign. */
const asPrinted = (v: number) => num(v, (String(v).split(".")[1] ?? "").length);

const levelText = (level: number | null | undefined) => (level == null ? "not recorded" : `${String(level)}%`);

/** The published-value checks on the other examples (#185): our estimate against the printed one, on that data. */
function Elsewhere({ rows: found }: { rows: ElsewhereRow[] }) {
  return (
    <>
      <h3 id="pf-elsewhere">Published values on other data</h3>
      <p className="muted pf-scale">
        Where nothing is printed for an analysis&apos;s own data set, or to check a method on the data its authors
        used, our result is compared with another published example. Each runs at the confidence level its source
        prints.
      </p>
      <div className="table-wrap">
        <table className="wb-table pf-table" aria-labelledby="pf-elsewhere">
          <thead>
            <tr>
              <th scope="col">Analysis</th>
              <th scope="col">Data</th>
              <th scope="col" className="num">
                Level
              </th>
              <th scope="col" className="num">
                Our estimate
              </th>
              <th scope="col" className="num">
                Published
              </th>
              <th scope="col">Published values</th>
            </tr>
          </thead>
          <tbody>
            {found.map((r) => (
              <tr key={r.check.test}>
                <th scope="row" className="pf-name">
                  {pathwayShort(r.pathway)}
                  <span className="th-label">{methodLine(r.pathway)}</span>
                  {r.asRatio && <span className="th-label">Estimates as ratios: the source prints only the ratio</span>}
                </th>
                <td>{r.check.dataset_label}</td>
                <td className="num">{levelText(r.check.level)}</td>
                <td className="num">{value(r.ours)}</td>
                <td className={r.published === null ? "num muted" : "num"}>
                  {r.published === null ? "none printed" : asPrinted(r.published)}
                </td>
                <td>
                  <VerdictText verdict={r.verdict} none="Not available" />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function VerdictText({ verdict, none, detail }: { verdict: Verdict; none: string; detail?: string | undefined }) {
  if (verdict === "none") return <span className="muted">{none}</span>;
  return (
    <span className={verdict === "pass" ? "pf-pass" : "pf-fail"}>
      {verdict === "pass" ? "Pass" : "Fails"}
      {detail ? ` · ${detail}` : ""}
    </span>
  );
}

const KIND_NAME: Record<Kind, string> = {
  published: "Published values",
  by_hand: "metafor called directly",
  r_code: "The R code we show",
};

const OUTCOME: Record<string, string> = {
  failed: "a value differs by more than the tolerance",
  error: "the test stopped with an error",
  skipped: "the test was skipped",
  missing: "the test didn't run",
};

function Failure({ pathway, check }: { pathway: PathwayRef; check: ProofCheck }) {
  const off = check.values.filter((v) => !v.passed);
  const why =
    check.outcome === "passed"
      ? check.values.length === 0
        ? "it compared no values"
        : "a value differs by more than the tolerance"
      : (OUTCOME[check.outcome] ?? check.outcome);
  return (
    <>
      <strong className="pf-fail">
        {pathwayShort(pathway)} ({nodeLabel(map, "method", pathway.method)}): {KIND_NAME[check.kind]}, on the{" "}
        {check.dataset_label}
        {check.level != null ? `, at ${String(check.level)}%` : ""}
      </strong>
      <span>: {why}.</span>
      {off.length > 0 && (
        <ul>
          {off.map((v) => (
            <li key={v.quantity}>
              {v.quantity}: ours {v.ours === null ? "missing" : String(v.ours)}, compared with{" "}
              {v.compared === null ? "nothing" : String(v.compared)} ({check.tolerance})
            </li>
          ))}
        </ul>
      )}
      <span className="th-label">{check.test}</span>
    </>
  );
}

const Tick = () => (
  <svg aria-hidden="true" width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round">
    <path d="M5 12l5 5L20 7" />
  </svg>
);

const Cross = () => (
  <svg aria-hidden="true" width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round">
    <path d="M6 6l12 12M18 6L6 18" />
  </svg>
);
