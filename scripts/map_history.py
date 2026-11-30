"""How the map changed between releases: the data for the Map history page (issue #192).

Reads the project's git history and writes frontend/public/map-history.json (git-ignored, like proof.json):

- one entry per release tag (v*), newest first, with the pathway counts by status before and after it and its
  net change from the release before;
- before them, the changes merged since the last tag, if any change the map;
- in each, one entry per pull request that changed spec/build_map.py or spec/pathways.lock.json: what it did to the pathways (removed, added, renamed,
  status moved, "new" badge on or off), or nothing, for a change to wording and cards only.

Each pull request is a squash-merge commit on main's first-parent line whose subject ends "(#<PR>)". Its effect
is the diff of spec/pathways.lock.json against the commit before it. Its issues are the ones GitHub records it
as closing, plus any "#<n>" in a parenthesis at the end of its title; the closing issues come from `gh`, so a
run needs the GitHub CLI, logged in.

A release's dates and one-line summary come from CHANGELOG.md.

    python3 scripts/map_history.py
"""

from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Callable
from typing import TypedDict

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "frontend" / "public" / "map-history.json"
LOCK = "spec/pathways.lock.json"
SPEC = ("spec/build_map.py", LOCK)
TIERS = ("framework", "group", "datatype", "outcome", "model", "method", "metric")
STATUSES = ("runnable", "planned", "specified", "to_check")

Pathway = tuple[str, ...]


class Entry(TypedDict):
    status: str
    new: bool


class Renamed(TypedDict):
    before: list[str]
    after: list[str]


class Moved(TypedDict):
    pathway: list[str]
    before: str
    after: str


class Diff(TypedDict):
    removed: list[list[str]]
    added: list[list[str]]
    renamed: list[Renamed]
    moved: list[Moved]
    badge_on: int
    badge_off: int


class Change(TypedDict):
    pr: int | None
    commit: str
    kind: str  # the commit type: feat, fix, docs, chore or ci ("" if none)
    date: str
    title: str
    issues: list[int]
    diff: Diff | None  # None: the pull request changed no pathway


class Release(TypedDict):
    tag: str | None  # None: merged since the last release
    date: str | None
    summary: str | None
    counts_before: dict[str, int] | None  # None for the first release
    counts_after: dict[str, int]
    net: Diff | None
    changes: list[Change]


def git(repo: pathlib.Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout


def lock_at(repo: pathlib.Path, ref: str) -> dict[Pathway, Entry]:
    """The pinned pathways at a commit. Before "new" existed (#109) the badge was the "added" flag."""
    try:
        text = git(repo, "show", f"{ref}:{LOCK}")
    except subprocess.CalledProcessError:
        return {}
    found: dict[Pathway, Entry] = {}
    for p in json.loads(text):
        found[tuple(str(p[t]) for t in TIERS)] = Entry(
            status=str(p["status"]), new=bool(p.get("new", p.get("added", False)))
        )
    return found


def counts(lock: dict[Pathway, Entry]) -> dict[str, int]:
    """Pathways by status, all of them, and how many carry the "new" badge."""
    c = Counter(e["status"] for e in lock.values())
    return {s: c.get(s, 0) for s in STATUSES} | {"all": len(lock), "new": sum(e["new"] for e in lock.values())}


def _renames(
    removed: set[Pathway], added: set[Pathway], before: set[Pathway], after: set[Pathway]
) -> dict[Pathway, Pathway]:
    """
    Pairs a removed pathway with an added one when they differ at one tier only, and that tier's old value is
    gone from the map while its new value is new to it: the option itself was renamed. Removing one pathway
    and adding another that differs only in, say, its model is not a rename, because both models still exist.
    """
    values_before = [{p[i] for p in before} for i in range(len(TIERS))]
    values_after = [{p[i] for p in after} for i in range(len(TIERS))]
    pairs: dict[Pathway, Pathway] = {}
    taken: set[Pathway] = set()
    for r in sorted(removed):
        candidates = [
            a
            for a in sorted(added - taken)
            if sum(x != y for x, y in zip(r, a, strict=True)) == 1
            and all(
                r[i] not in values_after[i] and a[i] not in values_before[i] for i in range(len(TIERS)) if r[i] != a[i]
            )
        ]
        if len(candidates) == 1:
            pairs[r] = candidates[0]
            taken.add(candidates[0])
    return pairs


def diff(before: dict[Pathway, Entry], after: dict[Pathway, Entry]) -> Diff:
    removed = set(before) - set(after)
    added = set(after) - set(before)
    renames = _renames(removed, added, set(before), set(after))
    kept = [(p, p) for p in sorted(set(before) & set(after))] + sorted(renames.items())
    moved = [
        Moved(pathway=list(a), before=before[b]["status"], after=after[a]["status"])
        for b, a in kept
        if before[b]["status"] != after[a]["status"]
    ]
    return Diff(
        removed=[list(p) for p in sorted(removed - set(renames))],
        added=[list(p) for p in sorted(added - set(renames.values()))],
        renamed=[Renamed(before=list(b), after=list(a)) for b, a in sorted(renames.items())],
        moved=moved,
        badge_on=sum(1 for b, a in kept if after[a]["new"] and not before[b]["new"]),
        badge_off=sum(1 for b, a in kept if before[b]["new"] and not after[a]["new"]),
    )


def is_empty(d: Diff) -> bool:
    return not (d["removed"] or d["added"] or d["renamed"] or d["moved"] or d["badge_on"] or d["badge_off"])


_PR = re.compile(r"\s*\(#(\d+)\)$")
_REFS = re.compile(r"\(([^()]*#\d+[^()]*)\)")
_TRAILING_REFS = re.compile(r"\s*\(([^()]*#\d+[^()]*)\)$")
_KIND = re.compile(r"^(feat|fix|docs|chore|ci)(?:\([^)]*\))?:\s*")


def _refs(text: str) -> list[int]:
    found: list[int] = []
    for m in re.finditer(r"#(\d+)(?:\s+to\s+#(\d+))?", text):
        start, end = int(m.group(1)), int(m.group(2) or m.group(1))
        found.extend(range(start, end + 1) if 0 <= end - start < 50 else (start, end))
    return found


def parse_subject(subject: str) -> tuple[int | None, str, str, list[int]]:
    """
    A squash-merge subject, "<kind>: <title> (<refs>) (#<PR>)": the PR number, the kind, the title without
    the kind and without trailing parentheses that hold issue numbers, and the issue numbers in any
    parenthesis of the title ("(#25)", "(#21 to #24)", "(design D2, part of #92)").
    """
    pr = None
    m = _PR.search(subject)
    if m:
        pr, subject = int(m.group(1)), subject[: m.start()]
    issues = [n for refs in _REFS.findall(subject) for n in _refs(refs)]
    while (m := _TRAILING_REFS.search(subject)) is not None:
        subject = subject[: m.start()]
    kind = ""
    if (k := _KIND.match(subject)) is not None:
        kind, subject = k.group(1), subject[k.end() :]
    return pr, kind, subject.strip(), issues


def gh_closing_issues(pr: int) -> list[int]:
    """The issues GitHub records the pull request as closing. Stops the run with a plain message if `gh` fails."""
    run = subprocess.run(
        ["gh", "pr", "view", str(pr), "--json", "closingIssuesReferences", "-q", ".closingIssuesReferences[].number"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if run.returncode != 0:
        raise SystemExit(
            f"map_history: `gh pr view {pr}` failed: {run.stderr.strip() or 'no message'}\n"
            "The script needs the GitHub CLI, logged in (gh auth login), or GH_TOKEN set."
        )
    return [int(n) for n in run.stdout.split()]


def changes(repo: pathlib.Path, since: str | None, until: str, closing: Callable[[int], list[int]]) -> list[Change]:
    """The pull requests that changed spec/ after `since` up to `until`, newest first."""
    span = f"{since}..{until}" if since else until
    log = git(repo, "log", "--first-parent", "--format=%H%x1f%ad%x1f%s", "--date=short", span, "--", *SPEC)
    found: list[Change] = []
    for line in log.splitlines():
        sha, date, subject = line.split("\x1f", 2)
        pr, kind, title, refs = parse_subject(subject)
        issues = sorted(set(refs) | (set(closing(pr)) if pr is not None else set()))
        d = diff(lock_at(repo, f"{sha}^"), lock_at(repo, sha))
        found.append(
            Change(pr=pr, commit=sha, kind=kind, date=date, title=title, issues=issues, diff=None if is_empty(d) else d)
        )
    return found


def changelog(repo: pathlib.Path) -> dict[str, tuple[str, str]]:
    """Each release's date and the first sentence of its notes, from CHANGELOG.md, by version ("0.1.2")."""
    path = repo / "CHANGELOG.md"
    if not path.exists():
        return {}
    found: dict[str, tuple[str, str]] = {}
    for m in re.finditer(r"^## (\S+) \((\d{4}-\d{2}-\d{2})\)\n\n(.+?)(?:\n\n|\Z)", path.read_text(), re.M | re.S):
        para = " ".join(m.group(3).split())
        first = re.match(r"(.+?[.!?])(?:\s|$)", para)
        found[m.group(1)] = (m.group(2), first.group(1) if first else para)
    return found


def history(repo: pathlib.Path = ROOT, closing: Callable[[int], list[int]] | None = None) -> list[Release]:
    """
    Every release, newest first, after the changes merged since the last one (if any change the map). A pull
    request's closing issues come from `closing`, by default from GitHub.
    """
    closing = closing or gh_closing_issues
    tags = git(repo, "tag", "--list", "v*", "--sort=v:refname", "--merged", "HEAD").split()
    notes = changelog(repo)
    releases: list[Release] = []
    previous: str | None = None
    for tag in tags:
        date, summary = notes.get(tag.removeprefix("v"), (None, None))
        before = lock_at(repo, previous) if previous else None
        after = lock_at(repo, tag)
        releases.append(
            Release(
                tag=tag,
                date=date,
                summary=summary,
                counts_before=counts(before) if before is not None else None,
                counts_after=counts(after),
                net=diff(before, after) if before is not None else None,
                changes=changes(repo, previous, tag, closing) if previous else [],
            )
        )
        previous = tag
    unreleased = changes(repo, previous, "HEAD", closing)
    if unreleased:
        before = lock_at(repo, previous) if previous else {}
        after = lock_at(repo, "HEAD")
        releases.append(
            Release(
                tag=None,
                date=None,
                summary=None,
                counts_before=counts(before),
                counts_after=counts(after),
                net=diff(before, after),
                changes=unreleased,
            )
        )
    return releases[::-1]


def main(repo: pathlib.Path = ROOT, out: pathlib.Path = OUT) -> int:
    data = {
        "commit": git(repo, "rev-parse", "HEAD").strip(),
        "tiers": list(TIERS),
        "statuses": list(STATUSES),
        "releases": history(repo),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n")
    print(f"wrote {out.relative_to(repo) if out.is_relative_to(repo) else out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
