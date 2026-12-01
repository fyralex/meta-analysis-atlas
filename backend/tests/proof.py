"""The Proof page's data (#163): what the validation tests checked, written as they run.

When `ATLAS_PROOF_OUT` names a file, the validation run writes there, for every runnable pathway, each test that
`RUNNABLE` in spec/build_map.py names for it. Each entry gives the test's kind, its outcome and the values it
compared. The file is built from `RUNNABLE`, not from whatever ran:
- a named test that didn't run is "missing", never a pass;
- a test `RUNNABLE` doesn't name isn't listed as a check.

Owner's decision on #150: Proof shows the last release's run, with its date and the R and metafor versions, and
never runs tests live.
"""

import datetime
import json
import os
import platform
import subprocess
from collections import defaultdict
from pathlib import Path
from typing import Any, Literal

import build_map as bm

OUT_ENV = "ATLAS_PROOF_OUT"
VERSION = 1

Kind = Literal["published", "by_hand", "r_code"]
KINDS: dict[str, Kind] = {
    "reference_page": "published",
    "reproduces_yusuf": "published",
    "reproduces_rothman": "published",
    "reproduces_the_normand": "published",
    "reproduces_the_curtis": "published",
    "called_by_hand": "by_hand",
    "called_directly": "r_code",
}
# how close each kind must be, in words (the tests' own tolerances)
TOLERANCE = {
    "published": "within half a unit in the last printed place",
    "by_hand": "relative difference under 1e-10 (absolute 1e-12 near zero)",
    "r_code": "relative difference under 1e-10 (absolute 1e-12 near zero)",
}

values: dict[str, list[dict[str, Any]]] = defaultdict(list)
outcomes: dict[str, str] = {}
levels: dict[str, float] = {}


def current_test() -> str | None:
    """The running test's node id, as `RUNNABLE` writes it."""
    running = os.environ.get("PYTEST_CURRENT_TEST")
    return running.rsplit(" (", 1)[0] if running else None


def record(quantity: str, ours: float | None, compared: float | None, passed: bool) -> None:
    """One value a validation test compared: called by the test helpers just before they assert."""
    node = current_test()
    if node is not None:
        values[node].append({"quantity": quantity, "ours": ours, "compared": compared, "passed": passed})


def record_level(level: float) -> None:
    """The confidence level (%) a published-value check ran its intervals at: the level its source prints."""
    node = current_test()
    if node is not None:
        levels[node] = level


def kind_of(test_id: str) -> Kind:
    name = test_id.split("::", 1)[1]
    for part, kind in KINDS.items():
        if part in name:
            return kind
    raise ValueError(f"no kind of check for {test_id}")


# the data each check runs on: the BCG example, the copy with one study that has no events in either group, or
# one of the other published examples (#174, #198), each by its id in backend/examples/
DATASETS = {
    "bcg": "BCG vaccine trials",
    "double zero": "BCG vaccine trials plus one study with no events in either group",
    "yusuf1985": "beta-blocker trials (Yusuf et al. 1985, table 6)",
    "rothman2008": "tolbutamide trial by age (Rothman et al. 2008, Table 15-1)",
    "normand1999": "stroke-unit trials and length of stay (Normand 1999)",
    "curtis1998": "experiments on elevated CO2 and woody plant mass (Hedges, Gurevitch & Curtis 1999)",
    "hart1999": "warfarin trials, strokes per person-year (Hart et al. 1999), as escalc() estimates",
    "steurer2006": "purine analogue trials, log hazard ratios (Steurer et al. 2006)",
    "bangertdrowns2004": "writing-to-learn studies, Hedges' g (Bangert-Drowns et al. 2004)",
    "michael2013": "brain-image experiments, mean differences (Michael et al. 2013)",
    "hart1999_irr": "warfarin trials, log rate ratios (Hart et al. 1999)",
    "hart1999_ird": "warfarin trials, rate differences (Hart et al. 1999)",
}
# the R-code checks for a continuous outcome run on the stroke-unit trials (#198); the others on the BCG trials
R_CODE_ON = {"test_every_continuous_pathway_equals_metafor_called_directly": "normand1999"}
# the R-code checks that run each pathway on its own data set, named last in the id (#199)
R_CODE_BY_ID = {"test_every_precomputed_pathway_equals_metafor_called_directly"}
# each published-value test, by its function's name, and the example it runs on (#185)
PUBLISHED_ON = {
    "test_random_effects_risk_ratio_reproduces_the_rma_uni_reference_page": "bcg",
    "test_mantel_haenszel_reproduces_the_rma_mh_reference_page": "bcg",
    "test_peto_reproduces_the_rma_peto_reference_page": "bcg",
    "test_peto_reproduces_yusuf_table_6": "yusuf1985",
    "test_mantel_haenszel_reproduces_rothman_table_15_1": "rothman2008",
    "test_random_effects_reproduces_the_normand_reference_page": "normand1999",
    "test_ratio_of_means_reproduces_the_curtis_reference_page": "curtis1998",
    "test_hazard_ratio_reproduces_the_steurer_reference_page": "steurer2006",
    "test_hedges_g_reproduces_the_bangertdrowns_reference_page": "bangertdrowns2004",
    "test_mean_difference_reproduces_the_michael_reference_page": "michael2013",
    "test_rate_ratio_reproduces_the_hart_reference_page": "hart1999_irr",
    "test_rate_difference_reproduces_the_hart_reference_page": "hart1999_ird",
}


def dataset_of(test_id: str) -> str:
    """A by-hand check names its data set last in its id ([...-bcg], [...-double zero], [...-normand1999]), and so
    does an R-code check in `R_CODE_BY_ID` (the precomputed ones, #199); any other R-code check runs on the example
    `R_CODE_ON` gives it, or the BCG trials; each published-value check on the example `PUBLISHED_ON`
    gives it.

    An id that names no known data set is an error, not a guess (#176 audit).
    """
    kind = kind_of(test_id)
    function = test_id.split("::", 1)[1].split("[", 1)[0]
    if kind == "r_code" and function not in R_CODE_BY_ID:
        return R_CODE_ON.get(function, "bcg")
    if kind == "published":
        if function in PUBLISHED_ON:
            return PUBLISHED_ON[function]
        raise ValueError(f"no data set for {test_id}")
    for dataset in DATASETS:
        if test_id.endswith(f"-{dataset}]"):
            return dataset
    raise ValueError(f"no data set in {test_id}")


def check_passed(check: dict[str, Any]) -> bool:
    """A check passed only if pytest says so and it compared at least one value, every one of them passed."""
    found = check["values"]
    return check["outcome"] == "passed" and bool(found) and all(v["passed"] for v in found)


def build(
    found_outcomes: dict[str, str],
    found_values: dict[str, list[dict[str, Any]]],
    run: dict[str, Any],
    found_levels: dict[str, float] | None = None,
) -> dict[str, Any]:
    """The file's contents, from the outcomes, values and levels one run recorded."""
    found_levels = found_levels or {}
    pathways = []
    framework, group = bm.RUNNABLE_PREFIX
    for (datatype, outcome, model, method, metric), tests in bm.RUNNABLE.items():
        checks = []
        for test_id in tests:
            kind = kind_of(test_id)
            dataset = dataset_of(test_id)
            checks.append(
                {
                    "test": test_id,
                    "kind": kind,
                    "dataset": dataset,
                    "dataset_label": DATASETS[dataset],
                    "outcome": found_outcomes.get(test_id, "missing"),
                    "tolerance": TOLERANCE[kind],
                    "level": found_levels.get(test_id),
                    "values": found_values.get(test_id, []),
                }
            )
        status = "passed" if checks and all(check_passed(c) for c in checks) else "not passed"
        pathways.append(
            {
                "pathway": {
                    "framework": framework,
                    "group": group,
                    "datatype": datatype,
                    "outcome": outcome,
                    "model": model,
                    "method": method,
                    "metric": metric,
                },
                "status": status,
                "checks": checks,
            }
        )
    passed = sum(p["status"] == "passed" for p in pathways)
    return {"version": VERSION, "run": run, "passed": passed, "total": len(pathways), "pathways": pathways}


def run_facts(r_service_url: str | None) -> dict[str, Any]:
    """When and with what the run was made: the date, R and metafor (from the R service), Python and the commit."""
    facts: dict[str, Any] = {
        "date": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "r": None,
        "metafor": None,
        "commit": _git("rev-parse", "HEAD"),
        "uncommitted_changes": bool(_git("status", "--porcelain")),
    }
    if r_service_url:
        try:
            import httpx

            health = httpx.get(f"{r_service_url}/health", timeout=5).json()
            facts["r"], facts["metafor"] = health.get("r"), health.get("metafor")
        except Exception:  # noqa: BLE001 (the file says the versions are unknown rather than failing the run)
            pass
    return facts


def _git(*args: str) -> str | None:
    try:
        done = subprocess.run(["git", *args], capture_output=True, text=True, timeout=10, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip()


def write(path: Path, r_service_url: str | None) -> None:
    content = build(outcomes, values, run_facts(r_service_url), levels)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content, indent=1) + "\n", encoding="utf-8")
