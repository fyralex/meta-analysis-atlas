"""The column spec, GET /api/v1/meta-analysis/spec and GET /api/v1/meta-analysis/template (#158).

The real map is used: its 24 runnable pathways are among the ones the plan builder supports (#149, #198). The
builder runs ahead of the map for the precomputed pathways (#199), which a copy of the map marks runnable here until
the map change that makes them runnable.
"""

import csv
import io
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import data_spec, plans
from app.config import DEFAULT_SPEC_DIR, Settings
from app.errors import ApiError
from app.main import create_app

from .support import LOCK, PRECOMPUTED_PATHWAYS, SUPPORTED_PATHWAYS, pathway, pid, ref

SPEC = data_spec.TWO_GROUP_BINARY


def client(spec: Path = DEFAULT_SPEC_DIR) -> TestClient:
    return TestClient(create_app(Settings(spec_dir=spec, r_service_url="http://r")))


def parse(text: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(text)))


def required_columns(spec: data_spec.DataSpec) -> list[str]:
    """The columns check_data asks for, read from its own errors on an empty row."""
    with pytest.raises(ApiError) as caught:
        data_spec.check_data([{}, {}], spec)
    return [f.path.removeprefix("data.0.") for f in caught.value.body.fields if f.path.startswith("data.0.")]


def test_the_template_header_is_exactly_what_the_check_requires() -> None:
    header, example = parse(data_spec.template_csv(SPEC))
    assert header == required_columns(SPEC) == ["study", "ai", "n1i", "ci", "n2i"]
    assert len(example) == len(header)


def test_the_example_row_passes_the_check() -> None:
    header, example = parse(data_spec.template_csv(SPEC))
    row: dict[str, Any] = {
        name: (value if name == "study" else int(value)) for name, value in zip(header, example, strict=True)
    }
    columns = data_spec.check_data([row, {**row, "study": "Another study"}], SPEC)
    assert columns["ai"] == [4, 4]


def test_the_example_is_the_first_bcg_trial() -> None:
    # Aronson 1948 in metadat's dat.bcg: tpos 4, tneg 119, cpos 11, cneg 128
    assert {c.name: c.example for c in SPEC.columns} == {
        "study": "Aronson 1948",
        "ai": "4",
        "n1i": str(4 + 119),
        "ci": "11",
        "n2i": str(11 + 128),
    }


def test_the_rules_name_every_check() -> None:
    rules = " ".join(SPEC.rules)
    assert f"At least {SPEC.min_studies} and at most {SPEC.max_studies} studies" in rules
    for pair in SPEC.events_totals:
        assert f"`{pair.events}` is between 0 and `{pair.total}`" in rules
        assert f"`{pair.total}` is at least 1" in rules
    assert "`study` is a label, different on every row" in rules


def test_the_runnable_pathways_are_supported() -> None:
    # the precomputed pathways (#199) are supported before the map marks them runnable
    runnable = [ref(p) for p in LOCK if p["status"] == "runnable"]
    left = [ref(p) for p in SUPPORTED_PATHWAYS if ref(p) not in runnable]
    assert left in ([], [ref(p) for p in PRECOMPUTED_PATHWAYS])
    assert all(p in [ref(s) for s in SUPPORTED_PATHWAYS] for p in runnable)


def expected_spec(p: dict[str, Any]) -> data_spec.DataSpec:
    if p["datatype"] == plans.PRECOMPUTED:
        return data_spec.TWO_GROUP_PRECOMPUTED[p["metric"]]
    if p["outcome"] == plans.BINARY:
        return SPEC
    return data_spec.TWO_GROUP_CONTINUOUS_POSITIVE if p["metric"] == "ROM" else data_spec.TWO_GROUP_CONTINUOUS


@pytest.mark.parametrize("p", SUPPORTED_PATHWAYS, ids=pid)
def test_every_runnable_pathway_has_its_spec_and_template(runnable_spec: Path, p: dict[str, Any]) -> None:
    c = client(runnable_spec)
    spec = c.get("/api/v1/meta-analysis/spec", params=ref(p))
    assert spec.status_code == 200, spec.text
    assert spec.json() == expected_spec(p).model_dump(mode="json")
    # the template's header is exactly what /run's check requires, for this pathway's own spec
    own = plans.data_spec(plans.PathwayRef.model_validate(ref(p)))
    assert parse(data_spec.template_csv(own))[0] == required_columns(own)
    template = c.get("/api/v1/meta-analysis/template", params=ref(p))
    assert template.status_code == 200
    assert template.headers["content-type"].startswith("text/csv")
    estimates = "-estimates" if p["datatype"] == plans.PRECOMPUTED else ""
    name = f"atlas-template-{p['method']}-{p['metric']}{estimates}.csv".lower()
    assert template.headers["content-disposition"] == f'attachment; filename="{name}"'
    assert template.text == data_spec.template_csv(expected_spec(p))


@pytest.mark.parametrize("endpoint", ["spec", "template"])
def test_a_pathway_that_is_not_runnable_is_a_409(endpoint: str) -> None:
    other = next(p for p in LOCK if p["status"] == "planned")
    response = client().get(f"/api/v1/meta-analysis/{endpoint}", params=ref(other))
    assert response.status_code == 409
    assert response.json()["code"] == "pathway_not_runnable"
    assert response.json()["details"] == {"status": "planned", "milestone": other["milestone"]}


@pytest.mark.parametrize("endpoint", ["spec", "template"])
def test_a_pathway_the_map_does_not_have_is_a_422(endpoint: str) -> None:
    params = pathway(plans.COMMON, "IV", "OR") | {"metric": "NOPE"}
    response = client().get(f"/api/v1/meta-analysis/{endpoint}", params=params)
    assert response.status_code == 422
    assert response.json()["code"] == "unknown_pathway"


@pytest.mark.parametrize("endpoint", ["spec", "template"])
def test_a_missing_or_unknown_query_field_is_an_invalid_request(endpoint: str) -> None:
    full = pathway(plans.COMMON, "IV", "OR")
    for params in ({k: v for k, v in full.items() if k != "metric"}, full | {"colour": "red"}):
        response = client().get(f"/api/v1/meta-analysis/{endpoint}", params=params)
        assert response.status_code == 422
        assert response.json()["code"] == "invalid_request"


def test_spec_and_template_do_not_document_an_r_service_error() -> None:
    # neither calls the R service (#170 audit)
    paths = client().get("/openapi.json").json()["paths"]
    for path in ("/api/v1/meta-analysis/spec", "/api/v1/meta-analysis/template"):
        codes = set(paths[path]["get"]["responses"])
        assert "502" not in codes and {"409", "422"} <= codes, (path, codes)
    assert "502" in paths["/api/v1/meta-analysis/run"]["post"]["responses"]
