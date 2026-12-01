"""The published examples (#162): GET /api/v1/examples, one example, its CSV, and the checks made when they load."""

import csv
import io
import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import DEFAULT_EXAMPLES_DIR, DEFAULT_SPEC_DIR, Settings
from app.errors import ApiError
from app.examples import Examples
from app.main import create_app
from app.map_data import MapData

from .support import CONTINUOUS_PATHWAYS, LOCK, TIERS, ref


def client(examples_dir: Path = DEFAULT_EXAMPLES_DIR, spec_dir: Path = DEFAULT_SPEC_DIR) -> TestClient:
    return TestClient(create_app(Settings(spec_dir=spec_dir, examples_dir=examples_dir, r_service_url="http://r")))


ARM, PRECOMPUTED_DATATYPE = "Arm-level summary data", "Precomputed estimate"


def runnable(outcome: str | None = None, datatype: str = ARM, metric: str | None = None) -> list[dict[str, str]]:
    """The map's runnable pathways, or those for one table: an example runs only with those for its own datatype and
    outcome, and for a table of precomputed estimates its own metric (#199)."""
    if outcome is None:
        return [ref(p) for p in LOCK if p["status"] == "runnable"]
    return [
        ref(p)
        for p in LOCK
        if p["status"] == "runnable"
        and (p["datatype"], p["outcome"]) == (datatype, outcome)
        and metric in (None, p["metric"])
    ]


def keys(pathways: list[dict[str, str]]) -> set[tuple[str, ...]]:
    return {tuple(p[t] for t in TIERS) for p in pathways}


def test_the_list_has_the_bcg_trials_with_what_they_run_with() -> None:
    body = client().get("/api/v1/examples").json()
    assert body["count"] == len(body["examples"]) == 10
    assert [e["id"] for e in body["examples"]] == [
        "bangertdrowns2004",
        "bcg",
        "curtis1998",
        "hart1999_ird",
        "hart1999_irr",
        "michael2013",
        "normand1999",
        "rothman2008",
        "steurer2006",
        "yusuf1985",
    ]
    bcg = body["examples"][1]
    assert (bcg["id"], bcg["title"], bcg["count"]) == ("bcg", "BCG vaccine trials", 13)
    assert bcg["source"]["url"] == "https://doi.org/10.1001/jama.1994.03510330076038"
    # not listed by hand: every runnable pathway whose table is the example's (the 12 arm-level binary ones today,
    # not the 8 binary ones for precomputed estimates, #199)
    assert keys(bcg["runs_with"]) == keys(runnable("Binary"))
    assert len(bcg["runs_with"]) == 12
    assert {(p["model"], p["method"], p["metric"]) for p in bcg["published_for"]} == {
        ("Random effects", "IV", "RR"),
        ("Common effect", "MH", "OR"),
        ("Common effect", "MH", "RR"),
        ("Common effect", "PETO", "PETO"),
    }
    assert "studies" not in bcg


@pytest.mark.parametrize(
    ("example_id", "count", "published_for", "levels"),
    [
        ("yusuf1985", 21, [("Common effect", "PETO", "PETO")], [95]),
        ("rothman2008", 2, [("Common effect", "MH", "RD"), ("Common effect", "MH", "RR")], [90, 90]),
    ],
)
def test_the_yusuf_and_rothman_examples_run_with_every_runnable_pathway(
    example_id: str, count: int, published_for: list[tuple[str, ...]], levels: list[float]
) -> None:
    body = client().get(f"/api/v1/examples/{example_id}").json()
    assert (body["count"], len(body["studies"])) == (count, count)
    assert keys(body["runs_with"]) == keys(runnable("Binary"))
    assert [(p["model"], p["method"], p["metric"]) for p in body["published_for"]] == published_for
    assert [p["level"] for p in body["published"]] == levels


def test_one_example_has_its_studies_ready_for_run() -> None:
    body = client().get("/api/v1/examples/bcg").json()
    with (DEFAULT_EXAMPLES_DIR / "bcg" / "studies.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert [s["study"] for s in body["studies"]] == [r["study"] for r in rows]
    assert body["studies"][0] == {"study": "Aronson 1948", "ai": 4, "n1i": 123, "ci": 11, "n2i": 139}
    assert body["labels"] == {"outcome": "tuberculosis", "treatment": "vaccinated", "control": "unvaccinated"}
    assert body["data_from"]["url"] == "https://wviechtb.github.io/metadat/reference/dat.bcg.html"
    assert all(entry["values"] and entry["url"].startswith("https://") for entry in body["published"])


def test_its_csv_is_the_file_itself() -> None:
    response = client().get("/api/v1/examples/bcg/studies.csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == 'attachment; filename="atlas-example-bcg.csv"'
    assert response.content == (DEFAULT_EXAMPLES_DIR / "bcg" / "studies.csv").read_bytes()
    assert len(list(csv.reader(io.StringIO(response.text)))) == 14


@pytest.mark.parametrize("url", ["/api/v1/examples/nope", "/api/v1/examples/nope/studies.csv"])
def test_an_unknown_example_is_a_404(url: str) -> None:
    response = client().get(url)
    assert response.status_code == 404
    assert response.json()["code"] == "unknown_example"


def test_runs_with_follows_the_map(tmp_path: Path) -> None:
    for name in ("map.json", "cards.json"):
        shutil.copy(DEFAULT_SPEC_DIR / name, tmp_path / name)
    data = json.loads((tmp_path / "map.json").read_text(encoding="utf-8"))
    first = runnable()[0]
    for p in data["pathways"]:
        if {t: p[t] for t in TIERS} == first:
            p["status"] = "planned"
    (tmp_path / "map.json").write_text(json.dumps(data), encoding="utf-8")
    before = {e["id"]: keys(e["runs_with"]) for e in client().get("/api/v1/examples").json()["examples"]}
    after = {
        e["id"]: keys(e["runs_with"]) for e in client(spec_dir=tmp_path).get("/api/v1/examples").json()["examples"]
    }
    assert after.keys() == before.keys()
    for example_id, runs_with in after.items():
        assert runs_with == before[example_id] - keys([first]), example_id


# ---- what loading refuses --------------------------------------------------------------------------------------------


def copy_bcg(tmp_path: Path, name: str = "bcg") -> Path:
    folder = tmp_path / name
    shutil.copytree(DEFAULT_EXAMPLES_DIR / "bcg", folder)
    return folder


def edit(folder: Path, **changes: Any) -> None:
    meta = json.loads((folder / "example.json").read_text(encoding="utf-8"))
    meta.update(changes)
    (folder / "example.json").write_text(json.dumps(meta), encoding="utf-8")


def load(tmp_path: Path) -> Examples:
    examples = Examples(tmp_path, MapData(DEFAULT_SPEC_DIR))
    examples.by_id  # noqa: B018 (reading it is what checks the files)
    return examples


def test_the_id_must_be_the_folders_name(tmp_path: Path) -> None:
    copy_bcg(tmp_path, "other")
    with pytest.raises(ValueError, match="must be the folder's name"):
        load(tmp_path)


def test_published_values_must_be_for_a_pathway_the_example_runs_with(tmp_path: Path) -> None:
    folder = copy_bcg(tmp_path)
    meta = json.loads((folder / "example.json").read_text(encoding="utf-8"))
    meta["published"][0]["pathway"] = {"model": "Random effects", "method": "GLMM", "metric": "OR"}
    edit(folder, published=meta["published"])
    with pytest.raises(ValueError, match="doesn't run with"):
        load(tmp_path)


def test_the_studies_go_through_the_upload_check(tmp_path: Path) -> None:
    folder = copy_bcg(tmp_path)
    text = (folder / "studies.csv").read_text(encoding="utf-8").replace("4,123", "400,123", 1)
    (folder / "studies.csv").write_text(text, encoding="utf-8")
    with pytest.raises(ApiError) as caught:
        load(tmp_path)
    assert caught.value.body.code == "invalid_data"


def test_a_column_the_table_does_not_use_is_refused(tmp_path: Path) -> None:
    folder = copy_bcg(tmp_path)
    lines = (folder / "studies.csv").read_text(encoding="utf-8").splitlines()
    rows = [f"{lines[0]},year", *(f"{line},1900" for line in lines[1:])]
    (folder / "studies.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="doesn't use"):
        load(tmp_path)


@pytest.mark.parametrize("level", [0, 100])
def test_a_published_level_must_be_between_0_and_100_percent(tmp_path: Path, level: float) -> None:
    folder = copy_bcg(tmp_path)
    meta = json.loads((folder / "example.json").read_text(encoding="utf-8"))
    meta["published"][0]["level"] = level
    edit(folder, published=meta["published"])
    with pytest.raises(ValueError):
        load(tmp_path)


def test_an_unknown_field_in_the_file_is_refused(tmp_path: Path) -> None:
    edit(copy_bcg(tmp_path), colour="red")
    with pytest.raises(ValueError):
        load(tmp_path)


# ---- the continuous examples (#198): checked now, listed once the map makes their pathways runnable ---------------


def test_the_continuous_examples_load_with_their_published_values() -> None:
    by_id = Examples(DEFAULT_EXAMPLES_DIR, MapData(DEFAULT_SPEC_DIR)).by_id
    normand, curtis = by_id["normand1999"], by_id["curtis1998"]
    assert (normand.count, curtis.count) == (9, 102)
    assert [p.metric for p in normand.published_for] == ["MD", "SMD_G", "ROM"]
    assert [(p.pathway.metric, p.estimator) for p in curtis.published] == [("ROM", "DL")]
    assert all(p.estimator is None for p in normand.published)


def test_an_example_with_no_runnable_pathway_is_not_listed_or_served(tmp_path: Path) -> None:
    """On a copy of the map with the arm-level continuous pathways planned again, Casebook doesn't offer what can't be
    run."""
    for name in ("map.json", "cards.json"):
        shutil.copy(DEFAULT_SPEC_DIR / name, tmp_path / name)
    data = json.loads((tmp_path / "map.json").read_text(encoding="utf-8"))
    for p in data["pathways"]:
        if p["status"] == "runnable" and (p["datatype"], p["outcome"]) == (ARM, "Continuous"):
            p["status"] = "planned"
    (tmp_path / "map.json").write_text(json.dumps(data), encoding="utf-8")
    app = client(spec_dir=tmp_path)
    listed = {e["id"] for e in app.get("/api/v1/examples").json()["examples"]}
    assert listed == {"bcg", "rothman2008", "yusuf1985", *PRECOMPUTED}
    for url in ("/api/v1/examples/normand1999", "/api/v1/examples/curtis1998/studies.csv"):
        assert app.get(url).status_code == 404


def test_the_continuous_examples_are_listed_now_their_pathways_are_runnable() -> None:
    """The real map (#198): the 12 continuous pathways are runnable, so Casebook lists Normand's and Curtis's data."""
    app = client()
    found = {e["id"]: e for e in app.get("/api/v1/examples").json()["examples"]}
    assert set(found) == {"bcg", "curtis1998", "normand1999", "rothman2008", "yusuf1985", *PRECOMPUTED}
    continuous = {(p["model"], p["method"], p["metric"]) for p in CONTINUOUS_PATHWAYS}
    assert keys(runnable("Continuous")) == keys([ref(p) for p in CONTINUOUS_PATHWAYS])
    # every mean is above 0 in both, so both run with all 12, the ratio of means included
    for example_id in ("normand1999", "curtis1998"):
        assert {(p["model"], p["method"], p["metric"]) for p in found[example_id]["runs_with"]} == continuous
        assert app.get(f"/api/v1/examples/{example_id}").status_code == 200
        assert app.get(f"/api/v1/examples/{example_id}/studies.csv").status_code == 200
    assert keys(found["bcg"]["runs_with"]) == keys(runnable("Binary"))


# ---- the precomputed examples (#199): each fits only its own metric's pathways ----------------------------------------

PRECOMPUTED = {
    "steurer2006": ("Time-to-event", "HR", 4, "Common effect"),
    "bangertdrowns2004": ("Continuous", "SMD_G", 48, "Random effects"),
    "michael2013": ("Continuous", "MD", 12, "Random effects"),
    "hart1999_irr": ("Count / person-time", "IRR", 6, "Random effects"),
    "hart1999_ird": ("Count / person-time", "IRD", 6, "Random effects"),
}


def test_the_precomputed_examples_are_listed_now_their_pathways_are_runnable() -> None:
    """The real map (#199): each precomputed example is listed and served, and runs with its own metric's two
    pathways only, the ones its published values are for among them."""
    app = client()
    found = {e["id"]: e for e in app.get("/api/v1/examples").json()["examples"]}
    for example_id, (outcome, metric, count, model) in PRECOMPUTED.items():
        summary = found[example_id]
        assert summary["count"] == count
        assert keys(summary["runs_with"]) == keys(runnable(outcome, PRECOMPUTED_DATATYPE, metric))
        assert {p["model"] for p in summary["runs_with"]} == {"Common effect", "Random effects"}
        assert [(p["model"], p["method"], p["metric"]) for p in summary["published_for"]] == [(model, "IV", metric)]
        assert app.get(f"/api/v1/examples/{example_id}").status_code == 200
        assert app.get(f"/api/v1/examples/{example_id}/studies.csv").status_code == 200


def test_a_precomputed_example_runs_only_with_its_own_metric(runnable_spec: Path) -> None:
    """Every metric's table has the same columns; the example's table names its metric, so a log hazard ratio is
    never offered as, say, a log odds ratio, and a mean difference never as Hedges' g."""
    by_id = Examples(DEFAULT_EXAMPLES_DIR, MapData(runnable_spec)).by_id
    for example_id, (outcome, metric, _, _) in PRECOMPUTED.items():
        runs_with = by_id[example_id].runs_with
        assert {(p.datatype, p.outcome, p.metric) for p in runs_with} == {("Precomputed estimate", outcome, metric)}
        assert {p.model for p in runs_with} == {"Common effect", "Random effects"}


def test_an_example_with_a_mean_of_0_does_not_run_with_the_ratio_of_means(tmp_path: Path, runnable_spec: Path) -> None:
    folder = tmp_path / "normand1999"
    shutil.copytree(DEFAULT_EXAMPLES_DIR / "normand1999", folder)
    text = (folder / "studies.csv").read_text(encoding="utf-8").replace('"Edinburgh",55,', '"Edinburgh",0,', 1)
    (folder / "studies.csv").write_text(text, encoding="utf-8")
    edit(folder, published=[])
    example = Examples(tmp_path, MapData(runnable_spec)).get("normand1999")
    assert {p.metric for p in example.runs_with} == {"MD", "SMD_G", "SMD_D", "SMDH", "SMD1"}


def test_published_values_need_not_wait_for_the_map_but_a_misfit_is_still_refused(tmp_path: Path) -> None:
    folder = tmp_path / "normand1999"
    shutil.copytree(DEFAULT_EXAMPLES_DIR / "normand1999", folder)
    meta = json.loads((folder / "example.json").read_text(encoding="utf-8"))
    meta["published"][0]["pathway"] = {"model": "Common effect", "method": "MH", "metric": "OR"}
    edit(folder, published=meta["published"])
    with pytest.raises(ValueError, match="doesn't run with"):
        load(tmp_path)


def test_an_estimator_is_refused_for_a_common_effect_entry(tmp_path: Path) -> None:
    folder = copy_bcg(tmp_path)
    meta = json.loads((folder / "example.json").read_text(encoding="utf-8"))
    meta["published"][1]["estimator"] = "DL"  # Mantel-Haenszel, common effect
    edit(folder, published=meta["published"])
    with pytest.raises(ValueError, match="no between-study variance"):
        load(tmp_path)


def test_an_unknown_estimator_is_refused(tmp_path: Path) -> None:
    folder = copy_bcg(tmp_path)
    meta = json.loads((folder / "example.json").read_text(encoding="utf-8"))
    meta["published"][0]["estimator"] = "GENQ"
    edit(folder, published=meta["published"])
    with pytest.raises(ValueError):
        load(tmp_path)


def test_a_served_example_has_published_values_only_for_pathways_it_runs_with() -> None:
    """#207 audit: Casebook must not link published values to an analysis it can't run."""
    app = client()
    for summary in app.get("/api/v1/examples").json()["examples"]:
        runs = {(p["model"], p["method"], p["metric"]) for p in summary["runs_with"]}
        assert {(p["model"], p["method"], p["metric"]) for p in summary["published_for"]} <= runs, summary["id"]
