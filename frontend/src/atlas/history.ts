// Map history (#192): the data scripts/map_history.py writes from git history (map-history.json), and the plain
// words the page shows for it. Nothing here decides anything about the map; it only reads what each pull request
// did to spec/pathways.lock.json.
import { STATUS_TEXT } from "../status";
import { STATUSES, type Status } from "../types/map";

export type Pathway = string[];

export interface Diff {
  removed: Pathway[];
  added: Pathway[];
  renamed: { before: Pathway; after: Pathway }[];
  moved: { pathway: Pathway; before: Status; after: Status }[];
  badge_on: number;
  badge_off: number;
}

export interface Change {
  pr: number | null;
  commit: string;
  kind: string;
  date: string;
  title: string;
  issues: number[];
  diff: Diff | null; // null: the pull request changed no pathway
}

export type Counts = Record<Status | "all" | "new", number>;

export interface Release {
  tag: string | null; // null: merged since the last release
  date: string | null;
  summary: string | null;
  counts_before: Counts | null; // null for the first release
  counts_after: Counts;
  net: Diff | null;
  changes: Change[];
}

export interface History {
  commit: string;
  tiers: string[];
  statuses: string[];
  releases: Release[]; // newest first
}

/** Where the build serves the history file: next to the page, at the site's base path. */
export const HISTORY_URL = `${import.meta.env.BASE_URL}map-history.json`;

/** The history file, or null when there is none here (a missing file, or something that isn't one). */
export async function loadHistory(url: string = HISTORY_URL): Promise<History | null> {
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
  return isHistory(body) ? body : null;
}

type Fields = Record<string, unknown>;
const isObject = (x: unknown): x is Fields => typeof x === "object" && x !== null && !Array.isArray(x);
const isStatus = (x: unknown): x is Status => (STATUSES as readonly unknown[]).includes(x);
const isPathway = (x: unknown): x is Pathway => Array.isArray(x) && x.every((v) => typeof v === "string");
const isStringOrNull = (x: unknown) => x === null || typeof x === "string";

const isCounts = (x: unknown): x is Counts =>
  isObject(x) && [...STATUSES, "all", "new"].every((k) => typeof x[k] === "number");

const isDiff = (x: unknown): x is Diff =>
  isObject(x) &&
  Array.isArray(x.removed) &&
  x.removed.every(isPathway) &&
  Array.isArray(x.added) &&
  x.added.every(isPathway) &&
  Array.isArray(x.renamed) &&
  x.renamed.every((r) => isObject(r) && isPathway(r.before) && isPathway(r.after)) &&
  Array.isArray(x.moved) &&
  x.moved.every((m) => isObject(m) && isPathway(m.pathway) && isStatus(m.before) && isStatus(m.after)) &&
  typeof x.badge_on === "number" &&
  typeof x.badge_off === "number";

const isChange = (x: unknown): x is Change =>
  isObject(x) &&
  (x.pr === null || typeof x.pr === "number") &&
  typeof x.commit === "string" &&
  typeof x.kind === "string" &&
  typeof x.date === "string" &&
  typeof x.title === "string" &&
  Array.isArray(x.issues) &&
  x.issues.every((n) => typeof n === "number") &&
  (x.diff === null || isDiff(x.diff));

const isRelease = (x: unknown): x is Release =>
  isObject(x) &&
  isStringOrNull(x.tag) &&
  isStringOrNull(x.date) &&
  isStringOrNull(x.summary) &&
  (x.counts_before === null || isCounts(x.counts_before)) &&
  isCounts(x.counts_after) &&
  (x.net === null || isDiff(x.net)) &&
  Array.isArray(x.changes) &&
  x.changes.every(isChange);

export const isHistory = (x: unknown): x is History =>
  isObject(x) &&
  typeof x.commit === "string" &&
  Array.isArray(x.releases) &&
  x.releases.length > 0 &&
  x.releases.every(isRelease);

const lower = (s: Status) => STATUS_TEXT[s].name.toLowerCase();

/** "16 removed · 8 to check → planned · "new" badge off 12": what a pull request did, in the page's words. */
export function effectText(d: Diff): string {
  const parts: string[] = [];
  if (d.removed.length) parts.push(`${String(d.removed.length)} removed`);
  if (d.added.length) parts.push(`${String(d.added.length)} added`);
  if (d.renamed.length) parts.push(`${String(d.renamed.length)} renamed`);
  for (const [move, n] of moves(d)) parts.push(`${String(n)} ${move}`);
  if (d.badge_off) parts.push(`"new" badge off ${String(d.badge_off)}`);
  if (d.badge_on) parts.push(`"new" badge on ${String(d.badge_on)}`);
  return parts.join(" · ");
}

/** The status moves, counted by "before → after", in the order statuses are listed. */
export function moves(d: Diff): [string, number][] {
  const counted = new Map<string, number>();
  const order = (s: Status) => STATUSES.indexOf(s);
  const sorted = [...d.moved].sort((a, b) => order(b.before) - order(a.before) || order(a.after) - order(b.after));
  for (const m of sorted) {
    const key = `${lower(m.before)} → ${lower(m.after)}`;
    counted.set(key, (counted.get(key) ?? 0) + 1);
  }
  return [...counted];
}

/** How many pathways the change lists behind "Show the pathways". */
export function pathwayCount(d: Diff): number {
  return d.removed.length + d.added.length + d.renamed.length + d.moved.length;
}

/**
 * A release's net change in one line: "564 → 540 pathways · 45 removed, 21 added (15 of each are renamed) · 89
 * fewer to check · the "new" badge on 350 → 3". The other statuses' counts are in the table above the releases.
 */
export function netText(r: Release): string {
  const after = r.counts_after;
  if (!r.counts_before || !r.net) return `${String(after.all)} pathways`;
  const before = r.counts_before;
  const d = r.net;
  if (isEmpty(d)) return `${String(after.all)} pathways, none changed`;
  const parts = [
    before.all === after.all
      ? `${String(after.all)} pathways, unchanged in number`
      : `${String(before.all)} → ${String(after.all)} pathways`,
  ];
  const removed = d.removed.length + d.renamed.length;
  const added = d.added.length + d.renamed.length;
  if (removed || added) {
    const renamed = d.renamed.length ? ` (${String(d.renamed.length)} of each are renamed)` : "";
    parts.push(`${String(removed)} removed, ${String(added)} added${renamed}`);
  }
  const runnable = after.runnable - before.runnable;
  if (runnable > 0) parts.push(`${String(runnable)} became runnable`);
  if (runnable < 0) parts.push(`${String(-runnable)} no longer runnable`);
  const toCheck = after.to_check - before.to_check;
  if (toCheck < 0) parts.push(`${String(-toCheck)} fewer to check`);
  if (toCheck > 0) parts.push(`${String(toCheck)} more to check`);
  if (before.new !== after.new) parts.push(`the "new" badge on ${String(before.new)} → ${String(after.new)}`);
  return parts.join(" · ");
}

export const isEmpty = (d: Diff) =>
  !(d.removed.length || d.added.length || d.renamed.length || d.moved.length || d.badge_on || d.badge_off);

/** "#16 to #19, #108": runs of three or more consecutive issues are shortened, as the mock-up writes them. */
export function issueRuns(issues: number[]): [number, number][] {
  const runs: [number, number][] = [];
  for (const n of [...issues].sort((a, b) => a - b)) {
    const last = runs.at(-1);
    if (last && n === last[1] + 1) last[1] = n;
    else runs.push([n, n]);
  }
  return runs.flatMap(([a, b]): [number, number][] =>
    b - a >= 2 ? [[a, b]] : a === b ? [[a, a]] : [
      [a, a],
      [b, b],
    ],
  );
}

/** The longest run of leading tiers every pathway shares, so a list can say it once ("…, then:"). */
export function sharedStart(pathways: Pathway[]): number {
  const first = pathways[0];
  if (first === undefined || pathways.length < 2) return 0;
  let n = 0;
  // at least one tier is always left to list
  while (n < first.length - 1 && pathways.every((p) => p[n] === first[n])) n++;
  return n;
}

/** CHANGELOG.md's heading for a release, as GitHub anchors it: "## 0.1.2 (2026-11-19)" -> "#012-2026-11-19". */
export function changelogAnchor(tag: string, date: string | null): string {
  const heading = `${tag.replace(/^v/, "")}${date ? ` (${date})` : ""}`;
  return heading
    .toLowerCase()
    .replace(/[^a-z0-9 -]/g, "")
    .replace(/ /g, "-");
}
