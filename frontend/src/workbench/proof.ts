// The Proof page's data (#167): the validation run's results file, as backend/tests/proof.py writes it (#163;
// shape in backend/README.md, "Proof data"). The page shows what the file says and nothing else: a check passes
// only when the file says it ran, compared at least one value, and every value passed.
import type { PathwayRef } from "../types/api";

export type Kind = "published" | "by_hand" | "r_code";

export interface ProofValue {
  quantity: string;
  ours: number | null;
  compared: number | null;
  passed: boolean;
}

export interface ProofCheck {
  test: string;
  kind: Kind;
  dataset: string;
  dataset_label: string;
  /** pytest's outcome: "passed", "failed", "error", "skipped", or "missing" when the named test didn't run. */
  outcome: string;
  tolerance: string;
  values: ProofValue[];
}

export interface ProofPathway {
  pathway: PathwayRef;
  status: string;
  checks: ProofCheck[];
}

export interface ProofRun {
  date: string;
  r: string | null;
  metafor: string | null;
  python: string | null;
  commit: string | null;
  uncommitted_changes: boolean | null;
}

export interface Proof {
  version: 1;
  passed: number;
  total: number;
  run: ProofRun;
  pathways: ProofPathway[];
}

/** Where the build serves the results file: next to the page, at the site's base path. */
export const PROOF_URL = `${import.meta.env.BASE_URL}proof.json`;

/** The results file, or null when there is none here (a missing file, or something that isn't one). */
export async function loadProof(url: string = PROOF_URL): Promise<Proof | null> {
  let response: Response;
  try {
    response = await fetch(url, { cache: "no-store" });
  } catch {
    return null;
  }
  if (!response.ok) return null;
  let body: unknown;
  try {
    body = await response.json();
  } catch {
    // a development server answers a missing file with the app's own page
    return null;
  }
  return isProof(body) ? body : null;
}

type Fields = Record<string, unknown>;
const isObject = (x: unknown): x is Fields => typeof x === "object" && x !== null && !Array.isArray(x);
const isNumberOrNull = (x: unknown) => x === null || typeof x === "number";
const KINDS: readonly unknown[] = ["published", "by_hand", "r_code"] satisfies Kind[];

const isValue = (v: unknown) =>
  isObject(v) && typeof v.quantity === "string" && isNumberOrNull(v.ours) && isNumberOrNull(v.compared) && typeof v.passed === "boolean";

const isCheck = (c: unknown) =>
  isObject(c) &&
  ["test", "dataset", "dataset_label", "outcome", "tolerance"].every((k) => typeof c[k] === "string") &&
  KINDS.includes(c.kind) &&
  Array.isArray(c.values) &&
  c.values.every(isValue);

const isPathway = (p: unknown) =>
  isObject(p) && isObject(p.pathway) && typeof p.status === "string" && Array.isArray(p.checks) && p.checks.every(isCheck);

/** The whole file has the shape the page reads, so a damaged file reads as no file rather than a broken page. */
function isProof(body: unknown): body is Proof {
  return (
    isObject(body) &&
    body.version === 1 &&
    isObject(body.run) &&
    typeof body.run.date === "string" &&
    Array.isArray(body.pathways) &&
    body.pathways.every(isPathway)
  );
}

/** A check passes when it ran and passed, compared at least one value, and every value passed. */
export const checkPassed = (c: ProofCheck): boolean =>
  c.outcome === "passed" && c.values.length > 0 && c.values.every((v) => v.passed);

export type Verdict = "pass" | "fail" | "none";

/** One kind of check on one pathway: "none" when the file lists no check of that kind for it. */
export function verdict(checks: readonly ProofCheck[]): Verdict {
  if (checks.length === 0) return "none";
  return checks.every(checkPassed) ? "pass" : "fail";
}

/** A pathway passes only when it has checks and every one passes; the file's own status must agree. */
export const pathwayPassed = (p: ProofPathway): boolean =>
  p.status === "passed" && p.checks.length > 0 && p.checks.every(checkPassed);

export const ofKind = (p: ProofPathway, kind: Kind): ProofCheck[] => p.checks.filter((c) => c.kind === kind);

/** The pooled estimate on the scale metafor reports, from a check that compared it. */
function estimateIn(checks: readonly ProofCheck[], side: "ours" | "compared"): number | null {
  for (const c of checks) {
    const v = c.values.find((x) => x.quantity === "estimate" || x.quantity.endsWith(".estimate"));
    if (v && v[side] !== null) return v[side];
  }
  return null;
}

export interface Row {
  pathway: PathwayRef;
  passed: boolean;
  /** Our estimate on the first data set (the main example), as the checks recorded it. */
  ours: number | null;
  /** The published estimate, when a reference page prints one. */
  published: number | null;
  publishedCheck: Verdict;
  byHand: Verdict;
  byHandSets: number;
  rCode: Verdict;
}

export function rows(proof: Proof): Row[] {
  return proof.pathways.map((p) => {
    const published = ofKind(p, "published");
    const byHand = ofKind(p, "by_hand");
    const rCode = ofKind(p, "r_code");
    const main = p.checks[0]?.dataset;
    const onMain = p.checks.filter((c) => c.dataset === main && c.kind !== "published");
    return {
      pathway: p.pathway,
      passed: pathwayPassed(p),
      ours: estimateIn(onMain, "ours") ?? estimateIn(published, "ours"),
      published: estimateIn(published, "compared"),
      publishedCheck: verdict(published),
      byHand: verdict(byHand),
      byHandSets: new Set(byHand.map((c) => c.dataset)).size,
      rCode: verdict(rCode),
    };
  });
}

/** Every check that didn't pass, with its pathway. */
export function failures(proof: Proof): { pathway: PathwayRef; check: ProofCheck }[] {
  return proof.pathways.flatMap((p) => p.checks.filter((c) => !checkPassed(c)).map((check) => ({ pathway: p.pathway, check })));
}

/** The data sets the checks used, by their labels, in the order the file first names them. */
export function datasets(proof: Proof): { id: string; label: string }[] {
  const seen = new Map<string, string>();
  for (const p of proof.pathways) for (const c of p.checks) if (!seen.has(c.dataset)) seen.set(c.dataset, c.dataset_label);
  return [...seen].map(([id, label]) => ({ id, label }));
}

/** The tolerance the file gives for a kind of check (the first it lists), if any. */
export function toleranceOf(proof: Proof, kind: Kind): string | undefined {
  for (const p of proof.pathways) for (const c of p.checks) if (c.kind === kind) return c.tolerance;
  return undefined;
}
