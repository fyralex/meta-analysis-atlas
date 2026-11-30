"""The Proof page's data (#163): built from RUNNABLE, never showing a pass it didn't see."""

import datetime
from collections import defaultdict
from pathlib import Path
from typing import Any

import build_map as bm
import pytest

from . import proof

RUN = {"date": "2026-11-20T12:00:00+00:00", "r": "4.5.3", "metafor": "5.0.1"}
NAMED = [test for tests in bm.RUNNABLE.values() for test in tests]


def test_every_test_runnable_names_is_listed_once_and_nothing_else() -> None:
    extra = "backend/tests/test_validation.py::test_something_else"
    content = proof.build({extra: "passed"}, {extra: [{"quantity": "x"}]}, RUN)
    listed = [c["test"] for p in content["pathways"] for c in p["checks"]]
    assert sorted(listed) == sorted(NAMED)
    assert len(listed) == len(set(listed))
    assert extra not in listed
    assert content["total"] == len(bm.RUNNABLE) == 12


def test_a_check_that_did_not_run_is_missing_never_a_pass() -> None:
    content = proof.build({}, {}, RUN)
    assert content["passed"] == 0
    assert all(p["status"] == "not passed" for p in content["pathways"])
    assert {c["outcome"] for p in content["pathways"] for c in p["checks"]} == {"missing"}


PASSED_VALUE = [{"quantity": "estimate", "ours": 1.0, "compared": 1.0, "passed": True}]


def all_values() -> dict[str, list[dict[str, Any]]]:
    return {test: PASSED_VALUE for test in NAMED}


def test_all_passed() -> None:
    content = proof.build(dict.fromkeys(NAMED, "passed"), all_values(), RUN)
    assert content["passed"] == content["total"] == 12
    assert content["run"] == RUN and content["version"] == proof.VERSION


@pytest.mark.parametrize("outcome", ["failed", "error", "skipped"])
def test_one_check_not_passed_marks_its_pathway(outcome: str) -> None:
    found = dict.fromkeys(NAMED, "passed")
    found[NAMED[0]] = outcome
    content = proof.build(found, all_values(), RUN)
    assert content["passed"] == 11
    bad = [p for p in content["pathways"] if p["status"] != "passed"]
    assert len(bad) == 1 and bad[0]["checks"][0]["outcome"] == outcome


def test_each_pathway_has_its_kinds_of_check_and_the_tolerances() -> None:
    content = proof.build({}, {}, RUN)
    published = 0
    for p in content["pathways"]:
        kinds = [c["kind"] for c in p["checks"]]
        assert kinds.count("r_code") == 1 and kinds.count("by_hand") == 2
        published += "published" in kinds
        assert all(c["tolerance"] == proof.TOLERANCE[c["kind"]] for c in p["checks"])
        assert set(p["pathway"]) == {"framework", "group", "datatype", "outcome", "model", "method", "metric"}
    assert published == 5  # MH RD's first published check is Rothman's (#185)


def test_the_values_a_test_recorded_go_with_it() -> None:
    recorded: dict[str, list[dict[str, Any]]] = {
        NAMED[0]: [{"quantity": "estimate", "ours": 1.0, "compared": 1.0, "passed": True}]
    }
    content = proof.build({}, recorded, RUN)
    first = next(c for p in content["pathways"] for c in p["checks"] if c["test"] == NAMED[0])
    assert first["values"] == recorded[NAMED[0]]


def test_record_files_values_under_the_running_test(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proof, "values", defaultdict(list))
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "backend/tests/test_validation.py::test_x[a-b c] (call)")
    proof.record("estimate", -0.5, -0.5, True)
    assert proof.values == {
        "backend/tests/test_validation.py::test_x[a-b c]": [
            {"quantity": "estimate", "ours": -0.5, "compared": -0.5, "passed": True}
        ]
    }


def test_the_run_facts_say_when_and_with_what() -> None:
    facts = proof.run_facts(None)
    assert datetime.datetime.fromisoformat(facts["date"]).tzinfo is not None
    assert facts["r"] is None and facts["metafor"] is None  # no R service given: unknown, not guessed
    assert facts["commit"] is None or len(facts["commit"]) == 40


def test_every_named_test_has_a_kind() -> None:
    assert {proof.kind_of(test) for test in NAMED} == {"published", "by_hand", "r_code"}
    with pytest.raises(ValueError):
        proof.kind_of("backend/tests/test_validation.py::test_unrelated")


def test_a_pass_needs_its_values_and_every_value_passed() -> None:
    found = dict.fromkeys(NAMED, "passed")
    no_values = all_values() | {NAMED[0]: []}
    assert proof.build(found, no_values, RUN)["passed"] == 11
    one_off = all_values() | {NAMED[0]: [*PASSED_VALUE, {"quantity": "se", "ours": 1, "compared": 2, "passed": False}]}
    assert proof.build(found, one_off, RUN)["passed"] == 11


def test_each_check_says_which_data_it_ran_on() -> None:
    content = proof.build({}, {}, RUN)
    for p in content["pathways"]:
        by_hand = [c["dataset"] for c in p["checks"] if c["kind"] == "by_hand"]
        assert sorted(by_hand) == ["bcg", "double zero"]
        assert all(c["dataset"] == "bcg" for c in p["checks"] if c["kind"] == "r_code")
        assert all(c["dataset_label"] == proof.DATASETS[c["dataset"]] for c in p["checks"])


def test_the_published_checks_on_other_examples_are_listed_under_their_pathways() -> None:
    """#185: Yusuf table 6 for Peto, Rothman Table 15-1 for Mantel-Haenszel RD and RR."""
    content = proof.build({}, {}, RUN)
    published = {
        (p["pathway"]["method"], p["pathway"]["metric"]): sorted(
            c["dataset"] for c in p["checks"] if c["kind"] == "published"
        )
        for p in content["pathways"]
    }
    assert {k: v for k, v in published.items() if v} == {
        ("IV", "RR"): ["bcg"],
        ("MH", "OR"): ["bcg"],
        ("MH", "RR"): ["bcg", "rothman2008"],
        ("MH", "RD"): ["rothman2008"],
        ("PETO", "PETO"): ["bcg", "yusuf1985"],
    }


def test_every_published_example_is_a_folder_in_backend_examples() -> None:
    examples = Path(__file__).resolve().parents[1] / "examples"
    assert set(proof.PUBLISHED_ON.values()) <= {d.name for d in examples.iterdir() if d.is_dir()}


V = "backend/tests/test_validation.py::"


# The continuous pathways' checks (#198), as the map PR will name them in RUNNABLE: each already has its kind and its
# data set here, so they show on Proof as soon as RUNNABLE names them
@pytest.mark.parametrize(
    ("test_id", "kind", "dataset"),
    [
        (
            V + "test_every_continuous_pathway_equals_metafor_called_directly[Random effects-IV-ROM]",
            "r_code",
            "normand1999",
        ),
        (
            V + "test_every_continuous_pathway_equals_metafor_called_by_hand[Common effect-IV-MD-normand1999]",
            "by_hand",
            "normand1999",
        ),
        (V + "test_random_effects_reproduces_the_normand_reference_page[SMD_G]", "published", "normand1999"),
        (V + "test_ratio_of_means_reproduces_the_curtis_reference_page", "published", "curtis1998"),
    ],
)
def test_the_continuous_checks_have_their_kind_and_data_set(test_id: str, kind: str, dataset: str) -> None:
    assert (proof.kind_of(test_id), proof.dataset_of(test_id)) == (kind, dataset)


def test_the_binary_r_code_checks_still_run_on_the_bcg_trials() -> None:
    assert proof.dataset_of(V + "test_every_pathway_equals_metafor_called_directly[Common effect-IV-OR]") == "bcg"


def test_a_published_check_with_no_known_data_set_is_an_error() -> None:
    with pytest.raises(ValueError, match="no data set"):
        proof.dataset_of("backend/tests/test_validation.py::test_ivs_reproduces_the_rma_uni_reference_page")


def test_the_level_a_check_ran_at_goes_with_it_and_is_null_when_not_recorded() -> None:
    rothman = next(t for t in NAMED if "rothman" in t and t.endswith("[RD]"))
    content = proof.build({}, {}, RUN, {rothman: 90.0})
    checks = {c["test"]: c for p in content["pathways"] for c in p["checks"]}
    assert checks[rothman]["level"] == 90.0
    assert all(c["level"] is None for t, c in checks.items() if t != rothman)


def test_record_level_files_it_under_the_running_test(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(proof, "levels", {})
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "backend/tests/test_validation.py::test_x[RD] (call)")
    proof.record_level(90.0)
    assert proof.levels == {"backend/tests/test_validation.py::test_x[RD]": 90.0}


# ---- the conftest hooks: outcomes from pytest's own reports ------------------------------------------------------


def report(nodeid: str, when: str, outcome: str) -> Any:
    from types import SimpleNamespace

    return SimpleNamespace(
        nodeid=nodeid, when=when, outcome=outcome, failed=outcome == "failed", skipped=outcome == "skipped"
    )


@pytest.mark.parametrize(
    ("reports", "expected"),
    [
        ([("setup", "passed"), ("call", "passed"), ("teardown", "passed")], "passed"),
        ([("setup", "passed"), ("call", "failed"), ("teardown", "passed")], "failed"),
        ([("setup", "failed")], "error"),
        ([("setup", "skipped")], "skipped"),
        ([("setup", "passed"), ("call", "passed"), ("teardown", "failed")], "error"),
    ],
    ids=["passed", "failed", "setup-error", "skipped", "teardown-error"],
)
def test_the_outcome_hook_never_turns_a_failure_into_a_pass(
    monkeypatch: pytest.MonkeyPatch, reports: list[tuple[str, str]], expected: str
) -> None:
    from . import conftest

    monkeypatch.setattr(proof, "outcomes", {})
    for when, outcome in reports:
        conftest.pytest_runtest_logreport(report("x::t", when, outcome))
    assert proof.outcomes == {"x::t": expected}


def test_a_new_run_removes_the_last_runs_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from . import conftest

    old = tmp_path / "proof.json"
    old.write_text("{}", encoding="utf-8")
    monkeypatch.setenv(proof.OUT_ENV, str(old))
    # the hook reads only the environment, so no real pytest.Session is needed here
    conftest.pytest_sessionstart(None)  # type: ignore[arg-type]
    assert not old.exists()


def test_a_by_hand_check_must_name_its_data_set() -> None:
    by_hand = "backend/tests/test_validation.py::test_every_pathway_equals_metafor_called_by_hand"
    assert proof.dataset_of(f"{by_hand}[Common effect-IV-OR-bcg]") == "bcg"
    assert proof.dataset_of(f"{by_hand}[Common effect-IV-OR-double zero]") == "double zero"
    with pytest.raises(ValueError, match="no data set"):
        proof.dataset_of(f"{by_hand}[Common effect-IV-OR-another]")
