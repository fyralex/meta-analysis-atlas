"""Helpers shared by the run tests (#148). Expected values come from spec/pathways.lock.json, read on its own."""

import json
import shutil
from pathlib import Path
from typing import Any

from app import plans
from app.config import DEFAULT_SPEC_DIR

LOCK: list[dict[str, Any]] = json.loads((DEFAULT_SPEC_DIR / "pathways.lock.json").read_text(encoding="utf-8"))
TIERS = ("framework", "group", "datatype", "outcome", "model", "method", "metric")


def is_supported(p: dict[str, Any]) -> bool:
    return (
        p["framework"] == plans.FRAMEWORK
        and p["group"] == plans.GROUP
        and p["metric"] in plans.SUPPORTED.get((p["datatype"], p["outcome"], p["model"], p["method"]), ())
    )


SUPPORTED_PATHWAYS = [p for p in LOCK if is_supported(p)]
ARM_PATHWAYS = [p for p in SUPPORTED_PATHWAYS if p["datatype"] == plans.ARM]
BINARY_PATHWAYS = [p for p in ARM_PATHWAYS if p["outcome"] == plans.BINARY]
CONTINUOUS_PATHWAYS = [p for p in ARM_PATHWAYS if p["outcome"] == plans.CONTINUOUS]
PRECOMPUTED_PATHWAYS = [p for p in SUPPORTED_PATHWAYS if p["datatype"] == plans.PRECOMPUTED]

# Small study tables for tests that don't reach R: counts for a binary outcome, means for a continuous one
BINARY_DATA: list[dict[str, Any]] = [
    {"study": "A", "ai": 4, "n1i": 123, "ci": 11, "n2i": 139},
    {"study": "B", "ai": 6, "n1i": 306, "ci": 29, "n2i": 303},
    {"study": "C", "ai": 0, "n1i": 50, "ci": 0, "n2i": 50},
]
CONTINUOUS_DATA: list[dict[str, Any]] = [
    {"study": "A", "m1i": 55, "sd1i": 47, "n1i": 155, "m2i": 75, "sd2i": 64, "n2i": 156},
    {"study": "B", "m1i": 27.5, "sd1i": 7, "n1i": 31, "m2i": 29, "sd2i": 4.2, "n2i": 32},
    {"study": "C", "m1i": 64, "sd1i": 17, "n1i": 75, "m2i": 119, "sd2i": 29, "n2i": 71},
]
PRECOMPUTED_DATA: list[dict[str, Any]] = [
    {"study": "A", "yi": -0.592, "sei": 0.345},
    {"study": "B", "yi": -0.0791, "sei": 0.0787},
    {"study": "C", "yi": 0.163, "sei": 0.312},
]


def sample_data(p: dict[str, Any]) -> list[dict[str, Any]]:
    if p["datatype"] == plans.PRECOMPUTED:
        return PRECOMPUTED_DATA
    return BINARY_DATA if p["outcome"] == plans.BINARY else CONTINUOUS_DATA


def pid(p: dict[str, Any]) -> str:
    """A test id for a supported pathway; precomputed ones say so, since their last three tiers repeat arm-level ones."""
    prefix = "precomputed-" if p["datatype"] == plans.PRECOMPUTED else ""
    return f"{prefix}{p['model']}-{p['method']}-{p['metric']}"


def ref(p: dict[str, Any]) -> dict[str, str]:
    return {t: p[t] for t in TIERS}


def pathway(model: str, method: str, metric: str, datatype: str = plans.ARM) -> dict[str, str]:
    found = [
        p
        for p in SUPPORTED_PATHWAYS
        if (p["datatype"], p["model"], p["method"], p["metric"]) == (datatype, model, method, metric)
    ]
    assert len(found) == 1
    return ref(found[0])


def make_spec(target: Path, runnable: list[dict[str, Any]]) -> Path:
    """Copy the spec to `target` with the given pathways marked runnable, as part C of #148 will in the real one."""
    for name in ("map.json", "cards.json"):
        shutil.copy(DEFAULT_SPEC_DIR / name, target / name)
    data = json.loads((target / "map.json").read_text(encoding="utf-8"))
    wanted = [ref(p) for p in runnable]
    for p in data["pathways"]:
        if ref(p) in wanted:
            p["status"] = "runnable"
    (target / "map.json").write_text(json.dumps(data), encoding="utf-8")
    return target
