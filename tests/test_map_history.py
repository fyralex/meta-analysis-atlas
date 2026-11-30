"""The Map history data (scripts/map_history.py, issue #192), on a small git repository made for each test."""

import json
import os
import pathlib
import subprocess

import map_history as mh
import pytest

IV = ["1. Interventional", "Two groups", "Arm-level", "Binary", "Random effects", "IV", "OR"]


def _p(**change: str) -> list[str]:
    """IV with some tiers changed, by tier name."""
    return [change.get(t, v) for t, v in zip(mh.TIERS, IV, strict=True)]


def _entry(p: list[str], status: str, new: bool = False) -> dict[str, object]:
    return dict(zip(mh.TIERS, p, strict=True)) | {"status": status, "new": new}


class Repo:
    def __init__(self, path: pathlib.Path) -> None:
        self.path = path
        self._git("init", "-q", "-b", "main")
        (path / "spec").mkdir()

    def _git(self, *args: str) -> None:
        subprocess.run(["git", *args], cwd=self.path, check=True, capture_output=True)

    def commit(self, subject: str, lock: list[dict[str, object]] | None = None, date: str = "2026-11-17") -> None:
        if lock is not None:
            (self.path / mh.LOCK).write_text(json.dumps(lock))
        else:
            with (self.path / "spec" / "build_map.py").open("a") as f:
                f.write(f"# {subject}\n")
        self._git("add", "-A")
        env = {"GIT_AUTHOR_DATE": f"{date}T12:00:00", "GIT_COMMITTER_DATE": f"{date}T12:00:00"}
        subprocess.run(
            ["git", "commit", "-q", "-m", subject], cwd=self.path, check=True, capture_output=True, env=_env() | env
        )

    def tag(self, name: str) -> None:
        self._git("tag", name)

    def changelog(self, text: str) -> None:
        (self.path / "CHANGELOG.md").write_text(text)


def _env() -> dict[str, str]:
    return dict(os.environ)


@pytest.fixture(autouse=True)
def _git_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{who}_EMAIL", "test@example.invalid")


def test_parses_a_squash_merge_subject() -> None:
    assert mh.parse_subject("feat: confirm the prognosis framework (#22, #25) (#129)") == (
        129,
        "feat",
        "confirm the prognosis framework",
        [22, 25],
    )
    assert mh.parse_subject("feat: accept four frameworks (#21 to #24) (#128)") == (
        128,
        "feat",
        "accept four frameworks",
        [21, 22, 23, 24],
    )
    # a reference in the middle of the title counts, and stays in the title
    assert mh.parse_subject("docs: settle three checks (#25): chapter dates (#125)") == (
        125,
        "docs",
        "settle three checks (#25): chapter dates",
        [25],
    )
    assert mh.parse_subject("feat: plain rules (design D2, part of #92) (#99)") == (99, "feat", "plain rules", [92])
    assert mh.parse_subject("Initial release") == (None, "", "Initial release", [])


def test_a_renamed_option_is_a_rename_but_a_changed_model_is_not() -> None:
    renamed = {
        tuple(_p(group="Old name")): mh.Entry(status="planned", new=False),
        tuple(_p(model="Common effect")): mh.Entry(status="planned", new=False),
    }
    after = {
        tuple(_p(group="New name")): mh.Entry(status="specified", new=False),
        tuple(_p(model="Common effect")): mh.Entry(status="planned", new=False),
    }
    d = mh.diff(renamed, after)
    assert d["renamed"] == [{"before": _p(group="Old name"), "after": _p(group="New name")}]
    assert d["removed"] == [] and d["added"] == []
    # a renamed pathway can move too
    assert d["moved"] == [{"pathway": _p(group="New name"), "before": "planned", "after": "specified"}]

    # both models still exist after the change, so this is one pathway out and another in
    before = {
        tuple(_p(model="Common effect")): mh.Entry(status="planned", new=False),
        tuple(_p(metric="RR")): mh.Entry(status="planned", new=False),
    }
    after = {
        tuple(_p()): mh.Entry(status="planned", new=False),
        tuple(_p(metric="RR")): mh.Entry(status="planned", new=False),
    }
    d = mh.diff(before, after)
    assert d["renamed"] == []
    assert d["removed"] == [_p(model="Common effect")]
    assert d["added"] == [IV]


def test_counts_the_new_badge_turning_off_and_on() -> None:
    before = {
        tuple(IV): mh.Entry(status="planned", new=True),
        tuple(_p(metric="RR")): mh.Entry(status="planned", new=False),
    }
    after = {
        tuple(IV): mh.Entry(status="planned", new=False),
        tuple(_p(metric="RR")): mh.Entry(status="planned", new=True),
    }
    d = mh.diff(before, after)
    assert (d["badge_off"], d["badge_on"]) == (1, 1)
    assert not mh.is_empty(d)
    assert mh.is_empty(mh.diff(after, after))


def test_history_of_releases_and_their_pull_requests(tmp_path: pathlib.Path) -> None:
    repo = Repo(tmp_path)
    repo.changelog(
        "# Changelog\n\n## 0.1.1 (2026-11-18)\n\nFour fixes. The pathways are unchanged.\n\n"
        "## 0.1.0 (2026-11-17)\n\nThe first release: the map.\n"
    )
    first = [
        _entry(IV, "planned", new=True),
        _entry(_p(metric="RR"), "to_check"),
        _entry(_p(group="Old name"), "specified"),
    ]
    repo.commit("Initial release", first)
    repo.tag("v0.1.0")
    renamed = [*first[:2], _entry(_p(group="New name"), "specified")]
    repo.commit("feat: the group's new name (#79) (#2)", renamed, date="2026-11-18")
    repo.commit("docs: a card's wording (#3)", date="2026-11-18")
    repo.tag("v0.1.1")
    later = [_entry(IV, "runnable"), _entry(_p(metric="RR"), "planned"), renamed[2]]
    repo.commit("feat: two pathways move (#4)", later, date="2026-11-20")

    closing = {2: [80], 3: [81], 4: [82]}
    releases = mh.history(tmp_path, lambda pr: closing.get(pr, []))

    assert [r["tag"] for r in releases] == [None, "v0.1.1", "v0.1.0"]

    unreleased, v011, v010 = releases
    assert unreleased["counts_before"] == {
        "runnable": 0,
        "planned": 1,
        "specified": 1,
        "to_check": 1,
        "all": 3,
        "new": 1,
    }
    assert unreleased["counts_after"] == {
        "runnable": 1,
        "planned": 1,
        "specified": 1,
        "to_check": 0,
        "all": 3,
        "new": 0,
    }
    [change] = unreleased["changes"]
    assert (change["pr"], change["kind"], change["title"], change["issues"]) == (4, "feat", "two pathways move", [82])
    assert change["date"] == "2026-11-20"
    assert change["diff"] is not None
    assert sorted((m["before"], m["after"]) for m in change["diff"]["moved"]) == [
        ("planned", "runnable"),
        ("to_check", "planned"),
    ]
    assert change["diff"]["badge_off"] == 1

    # newest first; a change to wording only has no diff; issues join the title's and GitHub's
    assert v011["date"] == "2026-11-18" and v011["summary"] == "Four fixes."
    assert [(c["pr"], c["issues"], c["diff"] is None) for c in v011["changes"]] == [
        (3, [81], True),
        (2, [79, 80], False),
    ]
    assert v011["net"] is not None and len(v011["net"]["renamed"]) == 1

    # the first release has its counts and nothing to compare with
    assert v010["counts_before"] is None and v010["net"] is None and v010["changes"] == []
    assert v010["counts_after"]["all"] == 3
    assert v010["summary"] == "The first release: the map."


def test_no_unreleased_section_when_nothing_changed_the_map_since_the_last_tag(tmp_path: pathlib.Path) -> None:
    repo = Repo(tmp_path)
    repo.commit("Initial release", [_entry(IV, "planned")])
    repo.tag("v0.1.0")
    (tmp_path / "README.md").write_text("not the map\n")
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "docs: the README (#5)"], cwd=tmp_path, check=True)
    assert [r["tag"] for r in mh.history(tmp_path, lambda pr: [])] == ["v0.1.0"]


def test_writes_the_file(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = Repo(tmp_path)
    repo.commit("Initial release", [_entry(IV, "planned")])
    repo.tag("v0.1.0")
    monkeypatch.setattr(mh, "gh_closing_issues", lambda pr: [])
    out = tmp_path / "out" / "map-history.json"
    assert mh.main(tmp_path, out) == 0
    data = json.loads(out.read_text())
    assert data["tiers"] == list(mh.TIERS)
    assert [r["tag"] for r in data["releases"]] == ["v0.1.0"]


def test_this_repository_s_history_matches_its_lock_files() -> None:
    """
    The page's counts (#192), on this repository's own history: the newest section ends at the lock file in HEAD,
    each release starts where the one before it ended, and each net change accounts for the count. Skipped in a
    clone without the release tags (a shallow checkout).
    """
    if not mh.git(mh.ROOT, "tag", "--list", "v*", "--merged", "HEAD").split():
        pytest.skip("no release tags in this clone")
    releases = mh.history(mh.ROOT, lambda pr: [])
    assert releases[0]["counts_after"] == mh.counts(mh.lock_at(mh.ROOT, "HEAD"))
    for newer, older in zip(releases, releases[1:], strict=False):
        assert newer["counts_before"] == older["counts_after"]
    for r in releases:
        after = r["counts_after"]
        assert sum(after[s] for s in mh.STATUSES) == after["all"]
        if r["tag"] is not None:
            assert after == mh.counts(mh.lock_at(mh.ROOT, r["tag"]))
        before, net = r["counts_before"], r["net"]
        if before is not None and net is not None:
            assert before["all"] - len(net["removed"]) + len(net["added"]) == after["all"]
