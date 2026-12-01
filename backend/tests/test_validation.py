"""Validation of POST /api/v1/meta-analysis/run against metafor (#148; CLAUDE.md rule 6).

These tests call the running R service (R_SERVICE_URL; scripts/check.sh starts one) and run with
`pytest -m integration`. Two kinds of check, on the BCG vaccine trials (`dat.bcg` in metadat, the data metafor's
reference pages use):

1. **Against metafor run directly.** Each result from /run is compared with the R code the response shows, run
   through Rscript on the same data. They are the same computation, so the tolerance is 1e-10 relative (absolute
   1e-12 near zero): anything larger is a bug, not rounding.
2. **Against published values.** metafor's reference pages print the results of these calls, rounded to 4 decimals
   (2 for I^2); each is compared to half a unit in its last printed place. The values, and where each is printed,
   are read from the example's file, backend/examples/bcg/example.json (#162), as are the data.
   - rma.uni, first example (REML, log risk ratios): https://wviechtb.github.io/metafor/reference/rma.uni.html
   - rma.mh, odds ratios and risk ratios: https://wviechtb.github.io/metafor/reference/rma.mh.html
   - rma.peto: https://wviechtb.github.io/metafor/reference/rma.peto.html
   The reference pages give no published output for the other pathways, so the others are checked by 1 and 3 only.
3. **Against metafor called by hand (#156).** 1 compares /run with code rendered from the same plan, so a bug in the
   plan builder would show in both. Here each pathway is compared with a metafor call written out in this file, on
   dat.bcg's own columns (ai = tpos, bi = tneg, ci = cpos, di = cneg; /run gets the totals n1i and n2i instead), with
   decision 0019's choices written explicitly. It uses neither the plan builder nor the R code renderer. 1e-10.

The two-group continuous pathways (#198; decision 0022) are checked the same way by 1 and 3, on metadat's
dat.normand1999, and by 2 against the values metadat's reference pages print for dat.normand1999 and dat.curtis1998,
in their own section below.

The two-group pathways with precomputed estimates (#199; decision 0023) are checked by 1 and 3 in their own section,
on published data: escalc()'s estimates and standard errors from dat.bcg, dat.normand1999 and dat.hart1999, and the
log hazard ratios dat.steurer2006 prints. A third check ties them to the arm-level pathways already validated:
pooling escalc()'s estimates with their standard errors gives the arm-level result.
"""

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import plans
from app.config import DEFAULT_EXAMPLES_DIR, DEFAULT_SPEC_DIR, Settings
from app.examples import Example, Examples, Published
from app.main import create_app
from app.map_data import MapData

from . import proof
from .support import BINARY_PATHWAYS, CONTINUOUS_PATHWAYS, PRECOMPUTED_PATHWAYS, pathway, pid, ref

pytestmark = pytest.mark.integration

REL = 1e-10
ABS = 1e-12
RUN = "/api/v1/meta-analysis/run"


@pytest.fixture(scope="module")
def client(runnable_spec: Path) -> TestClient:
    url = os.environ.get("R_SERVICE_URL")
    if not url:
        pytest.fail("R_SERVICE_URL is not set: run these through scripts/check.sh, or start r_service/run.R first.")
    return TestClient(create_app(Settings(spec_dir=runnable_spec, r_service_url=url)))


def rscript(code: str, tmp_path: Path) -> Any:
    """Run R code that ends by printing one JSON value, and return it."""
    script = tmp_path / "check.R"
    script.write_text(code, encoding="utf-8")
    # run in the temporary directory: the shown code's funnel() writes Rplots.pdf where R runs
    done = subprocess.run(
        ["Rscript", str(script)], capture_output=True, text=True, timeout=180, check=False, cwd=tmp_path
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


@pytest.fixture(scope="module")
def bcg() -> list[dict[str, Any]]:
    """The 13 BCG trials as study rows, from the example file Casebook serves (#162)."""
    return [dict(row) for row in BCG.studies]


def test_the_bcg_example_is_metadats_dat_bcg(tmp_path: Path) -> None:
    """The example file holds exactly metadat's counts, as events and totals, labelled by author and year."""
    code = (
        "d <- metadat::dat.bcg\n"
        "rows <- data.frame(study = paste(d$author, d$year), ai = d$tpos, n1i = d$tpos + d$tneg,"
        " ci = d$cpos, n2i = d$cpos + d$cneg)\n"
        "cat(jsonlite::toJSON(rows, dataframe = 'rows', auto_unbox = TRUE))\n"
    )
    assert BCG.studies == rscript(code, tmp_path)
    assert len(BCG.studies) == 13


# What the shown R code is asked to report, named as the response names it. A value metafor doesn't have is null.
EXTRACT = """
n <- function(x) if (is.null(x)) NA else unname(x[[1]])
# Q's degrees of freedom as metafor prints them, "Q(df = 12)"
qdf <- function(fit) {
  line <- grep("Q(df = ", capture.output(print(fit)), value = TRUE, fixed = TRUE)[[1]]
  as.numeric(strsplit(strsplit(line, "df = ", fixed = TRUE)[[1]][[2]], ")", fixed = TRUE)[[1]][[1]])
}
out <- list(
  estimate = n(fit$b), se = n(fit$se), ci_lower = n(fit$ci.lb), ci_upper = n(fit$ci.ub), zval = n(fit$zval),
  pval = n(fit$pval), tau2 = n(fit$tau2), i2 = n(fit$I2), h2 = n(fit$H2), q = n(fit$QE), q_pval = n(fit$QEp),
  q_df = n(qdf(fit)),
  k = n(fit$k)
)
if (exists("pred")) {
  out$ratio_estimate <- n(pred$pred)
  out$ratio_ci_lower <- n(pred$ci.lb)
  out$ratio_ci_upper <- n(pred$ci.ub)
  out$pi_lower <- n(pred$pi.lb)
  out$pi_upper <- n(pred$pi.ub)
}
if (exists("steps")) out$steps_estimate <- as.numeric(steps$estimate)
out$funnel_centre <- if (exists("ce")) n(ce$b) else n(fit$b)
cat(jsonlite::toJSON(out, digits = NA, auto_unbox = TRUE, na = "null"))
"""


def run(client: TestClient, path: dict[str, str], rows: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    response = client.post(RUN, json={"pathway": path, "data": rows, **extra})
    assert response.status_code == 200, response.text
    out: dict[str, Any] = response.json()
    return out


def close(got: float | None, want: float | None, what: str) -> None:
    if want is None or got is None:
        same = got is None and want is None
    else:
        same = bool(got == pytest.approx(want, rel=REL, abs=ABS))
    proof.record(what, got, want, same)
    if want is None:
        assert got is None, f"{what}: the service gave {got}, metafor has no value"
        return
    assert got is not None, f"{what}: the service gave no value, metafor gave {want}"
    assert got == pytest.approx(want, rel=REL, abs=ABS), what


def assert_matches_r(out: dict[str, Any], tmp_path: Path) -> None:
    """Every number in the response equals what its own R code gives."""
    direct = rscript(out["r_code"] + EXTRACT, tmp_path)
    for key, want in direct.items():
        if key in ("ratio_estimate", "ratio_ci_lower", "ratio_ci_upper"):
            close(out["ratio_scale"][key.removeprefix("ratio_")], want, key)
        elif key in ("pi_lower", "pi_upper"):
            # on the ratio scale for ratios; for a difference there is no `pred` and no key here
            close(out["ratio_scale"][key], want, key)
        elif key == "funnel_centre":
            close(out["funnel"]["centre"], want, key)
        elif key == "steps_estimate":
            assert [s["estimate"] for s in out["steps"]] == pytest.approx(want, rel=REL, abs=ABS)
        else:
            close(out["summary"][key], want, key)


@pytest.mark.parametrize("p", BINARY_PATHWAYS, ids=pid)
def test_every_pathway_equals_metafor_called_directly(
    client: TestClient, bcg: list[dict[str, Any]], p: dict[str, Any], tmp_path: Path
) -> None:
    out = run(client, ref(p), bcg)
    assert out["summary"]["k"] == 13
    assert out["left_out"] == []
    assert_matches_r(out, tmp_path)


@pytest.mark.parametrize("analysis", ["cumulative", "leave-one-out"])
@pytest.mark.parametrize(
    ("model", "method", "metric"),
    [
        (plans.RANDOM, "IV", "RR"),
        (plans.COMMON, "IV", "OR"),
        (plans.COMMON, "MH", "RD"),
        (plans.COMMON, "PETO", "PETO"),
    ],
)
def test_cumulative_and_leave_one_out_equal_metafor(
    client: TestClient, bcg: list[dict[str, Any]], tmp_path: Path, model: str, method: str, metric: str, analysis: str
) -> None:
    out = run(client, pathway(model, method, metric), bcg, analysis_type=analysis)
    assert len(out["steps"]) == 13
    assert_matches_r(out, tmp_path)


@pytest.mark.parametrize("estimator", ["DL", "HE", "HS", "HSk", "SJ", "ML", "REML", "EB", "PM", "PMM"])
@pytest.mark.parametrize("interval", ["z", "knha"])
def test_every_estimator_and_interval_equals_metafor(
    client: TestClient, bcg: list[dict[str, Any]], tmp_path: Path, estimator: str, interval: str
) -> None:
    options = {"estimator": estimator, "interval": interval, "level": 90}
    out = run(client, pathway(plans.RANDOM, "IV", "RR"), bcg, options=options)
    assert out["options"] == options
    assert_matches_r(out, tmp_path)


# ---- published values ----------------------------------------------------------------------------------------------


def half_unit(places: int) -> float:
    return 0.5 * 10.0**-places


# The published values are read from the example's own file (#162), the same one Casebook and Proof show.
BCG = Examples(DEFAULT_EXAMPLES_DIR, MapData(DEFAULT_SPEC_DIR)).get("bcg")


def published(model: str, method: str, metric: str) -> Published:
    found = [
        e for e in BCG.published if (e.pathway.model, e.pathway.method, e.pathway.metric) == (model, method, metric)
    ]
    assert len(found) == 1, (model, method, metric)
    return found[0]


def assert_published(out: dict[str, Any], entry: Published) -> None:
    """Each printed value, within half a unit in its last printed place, at the level the source prints."""
    assert entry.values
    assert out["options"]["level"] == entry.level, (entry.where, out["options"])
    assert out["options"].get("estimator") == entry.estimator, (entry.where, out["options"])
    proof.record_level(entry.level)
    for item in entry.values:
        part, key = item.quantity.split(".")
        ours = out[part][key]
        proof.record(
            item.quantity, ours, item.value, bool(ours == pytest.approx(item.value, abs=half_unit(item.places)))
        )
        assert out[part][key] == pytest.approx(item.value, abs=half_unit(item.places)), (entry.where, item.quantity)


def test_random_effects_risk_ratio_reproduces_the_rma_uni_reference_page(
    client: TestClient, bcg: list[dict[str, Any]]
) -> None:
    entry = published(plans.RANDOM, "IV", "RR")
    assert_published(run(client, pathway(plans.RANDOM, "IV", "RR"), bcg), entry)


# the parameters keep their ids ([OR-published0], [RR-published1]): RUNNABLE in spec/build_map.py names them
@pytest.mark.parametrize(
    ("metric", "published"),
    [("OR", published(plans.COMMON, "MH", "OR")), ("RR", published(plans.COMMON, "MH", "RR"))],
)
def test_mantel_haenszel_reproduces_the_rma_mh_reference_page(
    client: TestClient, bcg: list[dict[str, Any]], metric: str, published: Published
) -> None:
    out = run(client, pathway(plans.COMMON, "MH", metric), bcg)
    assert_published(out, published)
    assert out["summary"]["tau2"] == 0  # metafor reports no between-study variance as 0


def test_peto_reproduces_the_rma_peto_reference_page(client: TestClient, bcg: list[dict[str, Any]]) -> None:
    assert_published(run(client, pathway(plans.COMMON, "PETO", "PETO"), bcg), published(plans.COMMON, "PETO", "PETO"))


def test_every_published_value_in_the_example_is_checked() -> None:
    checked = {("Random effects", "IV", "RR"), ("Common effect", "MH", "OR"), ("Common effect", "MH", "RR")}
    checked |= {("Common effect", "PETO", "PETO")}
    assert {(e.pathway.model, e.pathway.method, e.pathway.metric) for e in BCG.published} == checked
    assert all(e.level == 95 for e in BCG.published)


# ---- more published examples (#174): Peto's method and Mantel-Haenszel where the BCG pages print nothing ------------

EXAMPLES = Examples(DEFAULT_EXAMPLES_DIR, MapData(DEFAULT_SPEC_DIR))
YUSUF = EXAMPLES.get("yusuf1985")
ROTHMAN = EXAMPLES.get("rothman2008")


def published_in(example: Example, method: str, metric: str) -> Published:
    found = [e for e in example.published if (e.pathway.method, e.pathway.metric) == (method, metric)]
    assert len(found) == 1, (example.id, method, metric)
    return found[0]


def test_the_yusuf_example_is_table_6_of_metadats_dat_yusuf1985(tmp_path: Path) -> None:
    """Every row of table 6 that has counts (Snow 1 has none), labelled by trial id and name."""
    code = (
        "d <- metadat::dat.yusuf1985\n"
        "d <- d[d$table == '6' & !is.na(d$ai), ]\n"
        "rows <- data.frame(study = paste(d$id, d$trial), ai = d$ai, n1i = d$n1i, ci = d$ci, n2i = d$n2i)\n"
        "cat(jsonlite::toJSON(rows, dataframe = 'rows', auto_unbox = TRUE))\n"
    )
    assert YUSUF.studies == rscript(code, tmp_path)
    assert len(YUSUF.studies) == 21


def test_the_rothman_example_is_table_15_1() -> None:
    """Table 15-1 as metafor's analysis page enters it (deaths and survivors): it is not in metadat.

    https://www.metafor-project.org/doku.php/analyses:rothman2008, "The Data": under 55, tolbutamide 8 died and
    98 survived, placebo 5 and 115; 55 or older, tolbutamide 22 and 76, placebo 16 and 69.
    """
    died_survived = {"Age <55": (8, 98, 5, 115), "Age 55+": (22, 76, 16, 69)}
    assert ROTHMAN.studies == [
        {"study": s, "ai": ai, "n1i": ai + bi, "ci": ci, "n2i": ci + di}
        for s, (ai, bi, ci, di) in died_survived.items()
    ]


def test_peto_reproduces_yusuf_table_6(client: TestClient) -> None:
    entry = published_in(YUSUF, "PETO", "PETO")
    out = run(client, pathway(plans.COMMON, "PETO", "PETO"), list(YUSUF.studies), options={"level": entry.level})
    assert_published(out, entry)
    # rma.peto leaves out the trials with no deaths in either group (decision 0019), and its own k still counts them
    assert out["left_out"] == ["1.12 Pitt", "1.15 Hutton", "2.2 Yusuf"]
    assert (out["summary"]["k"], out["summary"]["q_df"]) == (21, 17)


@pytest.mark.parametrize("metric", ["RD", "RR"])
def test_mantel_haenszel_reproduces_rothman_table_15_1(client: TestClient, metric: str) -> None:
    entry = published_in(ROTHMAN, "MH", metric)
    assert entry.level == 90  # the chapter's intervals
    out = run(client, pathway(plans.COMMON, "MH", metric), list(ROTHMAN.studies), options={"level": entry.level})
    assert out["options"]["level"] == 90
    assert_published(out, entry)


def test_every_published_value_in_the_other_examples_is_checked() -> None:
    assert set(EXAMPLES.by_id) == {
        "bcg",
        "yusuf1985",
        "rothman2008",
        "normand1999",
        "curtis1998",
        *PRECOMPUTED_EXAMPLES,
    }
    assert [(e.pathway.method, e.pathway.metric) for e in YUSUF.published] == [("PETO", "PETO")]
    assert [(e.pathway.method, e.pathway.metric) for e in ROTHMAN.published] == [("MH", "RD"), ("MH", "RR")]


# ---- studies with no events in either arm (decision 0019) ------------------------------------------------------------


def with_a_double_zero(bcg: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [*bcg, {"study": "Double zero", "ai": 0, "n1i": 40, "ci": 0, "n2i": 42}]


@pytest.mark.parametrize(
    ("model", "method", "metric", "dropped"),
    [
        (plans.COMMON, "IV", "OR", True),
        (plans.RANDOM, "IV", "RR", True),
        (plans.COMMON, "IV", "RD", False),
        (plans.RANDOM, "IV", "AS", False),
        (plans.COMMON, "MH", "OR", True),
        (plans.COMMON, "MH", "RD", False),  # rma.mh itself keeps them for a difference
        (plans.COMMON, "PETO", "PETO", True),
    ],
)
def test_a_study_with_no_events_in_either_arm_is_dropped_only_where_the_decision_says(
    client: TestClient, bcg: list[dict[str, Any]], tmp_path: Path, model: str, method: str, metric: str, dropped: bool
) -> None:
    out = run(client, pathway(model, method, metric), with_a_double_zero(bcg))
    assert out["left_out"] == (["Double zero"] if dropped else [])
    # metafor's own k for rma.mh and rma.peto still counts the dropped study, so the studies used are counted here
    assert sum(s["used"] for s in out["studies"]) == (13 if dropped else 14)
    assert_matches_r(out, tmp_path)


# ---- metafor called by hand, without the plan builder (#156) ----------------------------------------------------------

# Each pathway as a metafor user would write it, on a data frame `d` with dat.bcg's columns. Decision 0019 written out:
# REML and the Wald interval for random effects (rma's defaults, stated anyway), drop00 = TRUE for IV OR and RR only,
# and the functions' own zero-cell defaults otherwise (rma.mh and rma.peto default to drop00 = TRUE).
COUNTS = "ai = tpos, bi = tneg, ci = cpos, di = cneg, data = d"
BY_HAND: dict[str, str] = {
    "Common effect-IV-OR": f'rma(measure = "OR", {COUNTS}, method = "EE", drop00 = TRUE)',
    "Random effects-IV-OR": f'rma(measure = "OR", {COUNTS}, method = "REML", test = "z", drop00 = TRUE)',
    "Common effect-IV-RR": f'rma(measure = "RR", {COUNTS}, method = "EE", drop00 = TRUE)',
    "Random effects-IV-RR": f'rma(measure = "RR", {COUNTS}, method = "REML", test = "z", drop00 = TRUE)',
    "Common effect-IV-RD": f'rma(measure = "RD", {COUNTS}, method = "EE")',
    "Random effects-IV-RD": f'rma(measure = "RD", {COUNTS}, method = "REML", test = "z")',
    "Common effect-IV-AS": f'rma(measure = "AS", {COUNTS}, method = "EE")',
    "Random effects-IV-AS": f'rma(measure = "AS", {COUNTS}, method = "REML", test = "z")',
    "Common effect-MH-OR": f'rma.mh(measure = "OR", {COUNTS})',
    "Common effect-MH-RR": f'rma.mh(measure = "RR", {COUNTS})',
    "Common effect-MH-RD": f'rma.mh(measure = "RD", {COUNTS})',
    "Common effect-PETO-PETO": f"rma.peto({COUNTS})",
}
DATASETS = ("bcg", "double zero")
HAND_KEYS = ("estimate", "se", "ci_lower", "ci_upper", "zval", "tau2", "i2", "q", "k")


@pytest.fixture(scope="module")
def by_hand(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict[str, dict[str, float | None]]]:
    """Every call in BY_HAND on both data sets, in one Rscript run: {data set: {pathway id: summary}}."""
    calls = ",\n".join(f"  {json.dumps(name)} = function(d) {call}" for name, call in BY_HAND.items())
    code = f"""
suppressPackageStartupMessages(library(metafor))
bcg <- metadat::dat.bcg[, c("tpos", "tneg", "cpos", "cneg")]
# the study with_a_double_zero() adds: 0 of 40 and 0 of 42
sets <- list("bcg" = bcg, "double zero" = rbind(bcg, data.frame(tpos = 0, tneg = 40, cpos = 0, cneg = 42)))
fits <- list(
{calls}
)
n <- function(x) if (is.null(x)) NA else unname(x[[1]])
out <- lapply(sets, function(d) lapply(fits, function(f) {{
  fit <- f(d)
  list(estimate = n(fit$b), se = n(fit$se), ci_lower = n(fit$ci.lb), ci_upper = n(fit$ci.ub), zval = n(fit$zval),
       tau2 = n(fit$tau2), i2 = n(fit$I2), q = n(fit$QE), k = n(fit$k))
}}))
cat(jsonlite::toJSON(out, digits = NA, auto_unbox = TRUE, na = "null"))
"""
    result: dict[str, dict[str, dict[str, float | None]]] = rscript(code, tmp_path_factory.mktemp("by_hand"))
    return result


def test_the_hand_written_calls_cover_exactly_the_supported_pathways() -> None:
    assert set(BY_HAND) == {pid(p) for p in BINARY_PATHWAYS}


@pytest.mark.parametrize("dataset", DATASETS)
@pytest.mark.parametrize("p", BINARY_PATHWAYS, ids=pid)
def test_every_pathway_equals_metafor_called_by_hand(
    client: TestClient,
    bcg: list[dict[str, Any]],
    by_hand: dict[str, dict[str, dict[str, float | None]]],
    p: dict[str, Any],
    dataset: str,
) -> None:
    rows = bcg if dataset == "bcg" else with_a_double_zero(bcg)
    summary = run(client, ref(p), rows)["summary"]
    want = by_hand[dataset][pid(p)]
    for key in HAND_KEYS:
        close(summary[key], want[key], key)


# ---- the funnel plot's centre (#161, decision 0020) -------------------------------------------------------------


@pytest.mark.parametrize("metric", ["OR", "RR", "RD", "AS"])
def test_a_random_effects_funnel_is_centred_on_metafors_common_effect_estimate(
    client: TestClient,
    bcg: list[dict[str, Any]],
    by_hand: dict[str, dict[str, dict[str, float | None]]],
    metric: str,
) -> None:
    out = run(client, pathway(plans.RANDOM, "IV", metric), bcg)
    close(out["funnel"]["centre"], by_hand["bcg"][f"Common effect-IV-{metric}"]["estimate"], "centre")
    assert out["funnel"]["centre"] != pytest.approx(out["summary"]["estimate"])
    assert len(out["funnel"]["points"]) == 13


# ---- the interpretation sentence on real numbers (#160) -------------------------------------------------------------


def test_the_bcg_sentence_states_the_published_risk_ratio(client: TestClient, bcg: list[dict[str, Any]]) -> None:
    # rma.uni reference page: log RR -0.7145 (-1.0669 to -0.3622), i.e. RR 0.49 (0.34 to 0.70)
    labels = {"outcome": "tuberculosis", "treatment": "vaccinated", "control": "unvaccinated"}
    out = run(client, pathway(plans.RANDOM, "IV", "RR"), bcg, labels=labels)
    assert out["interpretation"]["text"] == (
        "On average across the 13 studies, the risk of tuberculosis in the vaccinated groups was 0.49 times the risk"
        " in the unvaccinated groups (95% CI 0.34 to 0.70). This is the average of effects that may differ between"
        " studies, not one shared effect."
    )


# ---- two groups, a continuous outcome (#198; decision 0022) ---------------------------------------------------------
#
# The 9 stroke-care trials of metadat's dat.normand1999 (length of hospital stay, days), which metafor's own pages use
# for MD and SMD. Every mean is above 0, so the ratio of means runs on them too. Published values for these pathways
# come with their Casebook example (#198, next PR); here every pathway is checked against metafor run directly (the R
# code the response shows) and against a metafor call written by hand, both to 1e-10.


@pytest.fixture(scope="module")
def normand(tmp_path_factory: pytest.TempPathFactory) -> list[dict[str, Any]]:
    """The 9 trials as study rows, labelled by their `source` (each is different)."""
    code = (
        "d <- metadat::dat.normand1999\n"
        "rows <- data.frame(study = d$source, m1i = d$m1i, sd1i = d$sd1i, n1i = d$n1i, m2i = d$m2i, sd2i = d$sd2i,"
        " n2i = d$n2i)\n"
        "cat(jsonlite::toJSON(rows, dataframe = 'rows', auto_unbox = TRUE, digits = NA))\n"
    )
    rows: list[dict[str, Any]] = rscript(code, tmp_path_factory.mktemp("normand"))
    assert len(rows) == 9
    return rows


@pytest.mark.parametrize("p", CONTINUOUS_PATHWAYS, ids=pid)
def test_every_continuous_pathway_equals_metafor_called_directly(
    client: TestClient, normand: list[dict[str, Any]], p: dict[str, Any], tmp_path: Path
) -> None:
    out = run(client, ref(p), normand)
    assert out["summary"]["k"] == 9
    assert out["left_out"] == []
    assert (out["ratio_scale"] is not None) == (p["metric"] == "ROM")
    assert_matches_r(out, tmp_path)


# Each pathway as a metafor user would write it on dat.normand1999's own columns, with decision 0022 written out:
# escalc's default variances and corrections, so only Cohen's d says correct = FALSE.
MEANS = "m1i = m1i, sd1i = sd1i, n1i = n1i, m2i = m2i, sd2i = sd2i, n2i = n2i, data = d"
MEASURES = {
    "MD": '"MD"',
    "SMD_G": '"SMD"',
    "SMD_D": '"SMD", correct = FALSE',
    "SMDH": '"SMDH"',
    "SMD1": '"SMD1"',
    "ROM": '"ROM"',
}
BY_HAND_CONTINUOUS: dict[str, str] = {}
for _metric, _measure in MEASURES.items():
    BY_HAND_CONTINUOUS[f"Common effect-IV-{_metric}"] = f'rma(measure = {_measure}, {MEANS}, method = "EE")'
    BY_HAND_CONTINUOUS[f"Random effects-IV-{_metric}"] = (
        f'rma(measure = {_measure}, {MEANS}, method = "REML", test = "z")'
    )


@pytest.fixture(scope="module")
def by_hand_continuous(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict[str, float | None]]:
    """Every call in BY_HAND_CONTINUOUS on dat.normand1999, in one Rscript run: {pathway id: summary}."""
    calls = ",\n".join(f"  {json.dumps(name)} = function(d) {call}" for name, call in BY_HAND_CONTINUOUS.items())
    code = f"""
suppressPackageStartupMessages(library(metafor))
d <- metadat::dat.normand1999
fits <- list(
{calls}
)
n <- function(x) if (is.null(x)) NA else unname(x[[1]])
out <- lapply(fits, function(f) {{
  fit <- f(d)
  list(estimate = n(fit$b), se = n(fit$se), ci_lower = n(fit$ci.lb), ci_upper = n(fit$ci.ub), zval = n(fit$zval),
       tau2 = n(fit$tau2), i2 = n(fit$I2), q = n(fit$QE), k = n(fit$k))
}})
cat(jsonlite::toJSON(out, digits = NA, auto_unbox = TRUE, na = "null"))
"""
    result: dict[str, dict[str, float | None]] = rscript(code, tmp_path_factory.mktemp("by_hand_continuous"))
    return result


def test_the_hand_written_continuous_calls_cover_exactly_the_continuous_pathways() -> None:
    assert set(BY_HAND_CONTINUOUS) == {pid(p) for p in CONTINUOUS_PATHWAYS}


@pytest.mark.parametrize("dataset", ["normand1999"])  # its id names the data set for Proof
@pytest.mark.parametrize("p", CONTINUOUS_PATHWAYS, ids=pid)
def test_every_continuous_pathway_equals_metafor_called_by_hand(
    client: TestClient,
    normand: list[dict[str, Any]],
    by_hand_continuous: dict[str, dict[str, float | None]],
    p: dict[str, Any],
    dataset: str,
) -> None:
    summary = run(client, ref(p), normand)["summary"]
    want = by_hand_continuous[pid(p)]
    for key in HAND_KEYS:
        close(summary[key], want[key], key)


@pytest.mark.parametrize("analysis", ["cumulative", "leave-one-out"])
@pytest.mark.parametrize(("model", "metric"), [(plans.RANDOM, "SMD_G"), (plans.COMMON, "MD"), (plans.RANDOM, "ROM")])
def test_continuous_cumulative_and_leave_one_out_equal_metafor(
    client: TestClient, normand: list[dict[str, Any]], tmp_path: Path, model: str, metric: str, analysis: str
) -> None:
    out = run(client, pathway(model, "IV", metric), normand, analysis_type=analysis)
    assert len(out["steps"]) == 9
    assert_matches_r(out, tmp_path)


@pytest.mark.parametrize("estimator", ["DL", "PM", "SJ"])
@pytest.mark.parametrize("interval", ["z", "knha"])
def test_continuous_estimators_and_intervals_equal_metafor(
    client: TestClient, normand: list[dict[str, Any]], tmp_path: Path, estimator: str, interval: str
) -> None:
    options = {"estimator": estimator, "interval": interval, "level": 90}
    out = run(client, pathway(plans.RANDOM, "IV", "SMD_G"), normand, options=options)
    assert out["options"] == options
    assert_matches_r(out, tmp_path)


@pytest.mark.parametrize("metric", list(MEASURES))
def test_a_random_effects_continuous_funnel_is_centred_on_metafors_common_effect_estimate(
    client: TestClient,
    normand: list[dict[str, Any]],
    by_hand_continuous: dict[str, dict[str, float | None]],
    metric: str,
) -> None:
    out = run(client, pathway(plans.RANDOM, "IV", metric), normand)
    close(out["funnel"]["centre"], by_hand_continuous[f"Common effect-IV-{metric}"]["estimate"], "centre")
    assert len(out["funnel"]["points"]) == 9


def test_the_normand_sentence_states_hedges_g(client: TestClient, normand: list[dict[str, Any]]) -> None:
    out = run(client, pathway(plans.RANDOM, "IV", "SMD_G"), normand)
    g = out["summary"]
    assert (round(g["estimate"], 2), round(g["ci_lower"], 2), round(g["ci_upper"], 2)) == (-0.54, -1.14, 0.07)
    assert "was −0.54 (95% CI −1.14 to 0.07)" in out["interpretation"]["text"]


# ---- published values for the continuous pathways (#198): the Casebook examples normand1999 and curtis1998 ----------
#
# metadat's reference pages print these results, rounded to 4 decimals (2 for I^2, H^2 and the back-transformed
# ratios); each is compared to half a unit in its last printed place, as for the BCG pages. The pages are built with
# metafor 5, whose ROM has the bias correction on by default (decision 0022): on dat.curtis1998 the page's Q,
# 765.9358, is the corrected one (without it, Q is 769.0185), so the default is what these values check and no
# tolerance is widened for it. They are not Hedges, Gurevitch & Curtis's own 1999 numbers, which have no correction.

NORMAND = EXAMPLES.by_id["normand1999"]
CURTIS = EXAMPLES.by_id["curtis1998"]


def test_the_normand_example_is_metadats_dat_normand1999(normand: list[dict[str, Any]]) -> None:
    """The example file holds exactly metadat's means, SDs and sizes, labelled by each trial's source."""
    assert NORMAND.studies == normand


def test_the_curtis_example_is_metadats_dat_curtis1998(tmp_path: Path) -> None:
    """All 102 rows, labelled by paper and observation number (the observation number is unique)."""
    code = (
        "d <- metadat::dat.curtis1998\n"
        "stopifnot(!anyDuplicated(d$id))\n"
        "rows <- data.frame(study = paste('Paper', d$paper, 'obs.', d$id), m1i = d$m1i, sd1i = d$sd1i, n1i = d$n1i,"
        " m2i = d$m2i, sd2i = d$sd2i, n2i = d$n2i)\n"
        "cat(jsonlite::toJSON(rows, dataframe = 'rows', auto_unbox = TRUE, digits = NA))\n"
    )
    assert CURTIS.studies == rscript(code, tmp_path)
    assert len(CURTIS.studies) == 102


def run_published(
    client: TestClient, studies: list[dict[str, Any]], entry: Published, datatype: str = plans.ARM
) -> dict[str, Any]:
    """/run with the options the source printed its values at: its level, and its estimator if not the default."""
    options: dict[str, Any] = {"level": entry.level}
    if entry.estimator is not None:
        options["estimator"] = entry.estimator
    p = entry.pathway
    return run(client, pathway(p.model, p.method, p.metric, datatype), studies, options=options)


@pytest.mark.parametrize("metric", ["MD", "SMD_G", "ROM"])
def test_random_effects_reproduces_the_normand_reference_page(client: TestClient, metric: str) -> None:
    entry = published_in(NORMAND, "IV", metric)
    assert (entry.pathway.model, entry.estimator) == (plans.RANDOM, None)  # REML, the page's default
    assert_published(run_published(client, list(NORMAND.studies), entry), entry)


def test_ratio_of_means_reproduces_the_curtis_reference_page(client: TestClient) -> None:
    entry = published_in(CURTIS, "IV", "ROM")
    assert (entry.pathway.model, entry.estimator) == (plans.RANDOM, "DL")
    out = run_published(client, list(CURTIS.studies), entry)
    assert out["summary"]["k"] == 102
    assert_published(out, entry)


def test_every_published_value_in_the_continuous_examples_is_checked() -> None:
    assert [(e.pathway.model, e.pathway.metric) for e in NORMAND.published] == [
        (plans.RANDOM, "MD"),
        (plans.RANDOM, "SMD_G"),
        (plans.RANDOM, "ROM"),
    ]
    assert [(e.pathway.model, e.pathway.metric) for e in CURTIS.published] == [(plans.RANDOM, "ROM")]
    assert all(e.level == 95 for e in [*NORMAND.published, *CURTIS.published])


# ---- precomputed estimates (#199; decision 0023) ---------------------------------------------------------------------
#
# Each metric's estimates come from published data, built in R and sent to /run as JSON at full precision (15
# significant digits): escalc() on dat.bcg (author and year as labels) for the binary metrics and for the
# proportional odds ratio, which has no open published example (#209) and is a log odds ratio on a two-category
# scale; on dat.normand1999 (its source) for the continuous ones; on dat.hart1999 (its study) for the rates; and
# dat.steurer2006's printed log hazard ratios and standard errors (author and year). The published values for these
# pathways come with their Casebook examples (#199, next PR).

METRIC_DATA = {
    **dict.fromkeys(("OR", "RR", "RD", "AS", "POR"), "bcg"),
    **dict.fromkeys(("MD", "SMD_G", "SMD_D", "SMDH", "SMD1", "ROM"), "normand1999"),
    **dict.fromkeys(("IRR", "IRD", "IRSD"), "hart1999"),
    "HR": "steurer2006",
}
# each metric's estimates as R computes them from the data set's own columns; `s` is the data set
ESTIMATES_R = {
    "OR": 'escalc("OR", ai = tpos, bi = tneg, ci = cpos, di = cneg, data = s)',
    "RR": 'escalc("RR", ai = tpos, bi = tneg, ci = cpos, di = cneg, data = s)',
    "RD": 'escalc("RD", ai = tpos, bi = tneg, ci = cpos, di = cneg, data = s)',
    "AS": 'escalc("AS", ai = tpos, bi = tneg, ci = cpos, di = cneg, data = s)',
    "POR": 'escalc("OR", ai = tpos, bi = tneg, ci = cpos, di = cneg, data = s)',
    **{
        metric: f"escalc({measure}, m1i = m1i, sd1i = sd1i, n1i = n1i, m2i = m2i, sd2i = sd2i, n2i = n2i, data = s)"
        for metric, measure in MEASURES.items()
    },
    "IRR": 'escalc("IRR", x1i = x1i, t1i = t1i, x2i = x2i, t2i = t2i, data = s)',
    "IRD": 'escalc("IRD", x1i = x1i, t1i = t1i, x2i = x2i, t2i = t2i, data = s)',
    "IRSD": 'escalc("IRSD", x1i = x1i, t1i = t1i, x2i = x2i, t2i = t2i, data = s)',
}
DATA_R = {
    "bcg": ("metadat::dat.bcg", "paste(s$author, s$year)"),
    "normand1999": ("metadat::dat.normand1999", "s$source"),
    "hart1999": ("metadat::dat.hart1999", "s$study"),
    "steurer2006": ("metadat::dat.steurer2006", "paste(s$author, s$year)"),
}
STUDY_COUNTS = {"bcg": 13, "normand1999": 9, "hart1999": 6, "steurer2006": 4}


@pytest.fixture(scope="module")
def estimates(tmp_path_factory: pytest.TempPathFactory) -> dict[str, list[dict[str, Any]]]:
    """Each metric's study rows, {metric: [{study, yi, sei}]}, from one Rscript run."""
    parts = []
    for metric, dataset in METRIC_DATA.items():
        data, labels = DATA_R[dataset]
        if metric == "HR":
            frame = f"data.frame(study = {labels}, yi = s$lnHR, sei = s$selnHR)"
        else:
            frame = f"local({{ e <- {ESTIMATES_R[metric]}; data.frame(study = {labels}, yi = as.numeric(e$yi),"
            frame += " sei = sqrt(as.numeric(e$vi))) })"
        parts.append(f"  {metric} = local({{ s <- {data}; {frame} }})")
    code = (
        "suppressPackageStartupMessages(library(metafor))\nout <- list(\n"
        + ",\n".join(parts)
        + "\n)\ncat(jsonlite::toJSON(out, dataframe = 'rows', digits = NA))\n"
    )
    found: dict[str, list[dict[str, Any]]] = rscript(code, tmp_path_factory.mktemp("estimates"))
    for metric, rows in found.items():
        assert len(rows) == STUDY_COUNTS[METRIC_DATA[metric]], metric
    return found


def precomputed_id(p: dict[str, Any]) -> str:
    """The pathway's id with its data set last, as Proof reads the data set from a check's id."""
    return f"{pid(p)}-{METRIC_DATA[p['metric']]}"


@pytest.mark.parametrize("p", PRECOMPUTED_PATHWAYS, ids=precomputed_id)
def test_every_precomputed_pathway_equals_metafor_called_directly(
    client: TestClient, estimates: dict[str, list[dict[str, Any]]], p: dict[str, Any], tmp_path: Path
) -> None:
    rows = estimates[p["metric"]]
    out = run(client, ref(p), rows)
    assert out["summary"]["k"] == len(rows)
    assert out["left_out"] == []
    assert (out["ratio_scale"] is not None) == (p["metric"] in plans.RATIOS)
    assert_matches_r(out, tmp_path)


# Each pathway as a metafor user would write it on the data set's own columns: escalc() then rma() with the sampling
# variances, or for the hazard ratios rma() with the printed log HRs and their standard errors. Neither the plan
# builder, nor the R code renderer, nor the JSON route of the estimates is used.
BY_HAND_PRECOMPUTED: dict[str, str] = {}
for _p in PRECOMPUTED_PATHWAYS:
    _model = 'method = "EE"' if _p["model"] == plans.COMMON else 'method = "REML", test = "z"'
    if _p["metric"] == "HR":
        _call = f"rma(lnHR, sei = selnHR, data = s, {_model})"
    else:
        _call = f"rma(yi, vi, data = {ESTIMATES_R[_p['metric']]}, {_model})"
    BY_HAND_PRECOMPUTED[pid(_p)] = f"local({{ s <- {DATA_R[METRIC_DATA[_p['metric']]][0]}; {_call} }})"


@pytest.fixture(scope="module")
def by_hand_precomputed(tmp_path_factory: pytest.TempPathFactory) -> dict[str, dict[str, float | None]]:
    """Every call in BY_HAND_PRECOMPUTED, in one Rscript run: {pathway id: summary}."""
    calls = ",\n".join(f"  {json.dumps(name)} = function() {call}" for name, call in BY_HAND_PRECOMPUTED.items())
    code = f"""
suppressPackageStartupMessages(library(metafor))
fits <- list(
{calls}
)
n <- function(x) if (is.null(x)) NA else unname(x[[1]])
out <- lapply(fits, function(f) {{
  fit <- f()
  list(estimate = n(fit$b), se = n(fit$se), ci_lower = n(fit$ci.lb), ci_upper = n(fit$ci.ub), zval = n(fit$zval),
       tau2 = n(fit$tau2), i2 = n(fit$I2), q = n(fit$QE), k = n(fit$k))
}})
cat(jsonlite::toJSON(out, digits = NA, auto_unbox = TRUE, na = "null"))
"""
    result: dict[str, dict[str, float | None]] = rscript(code, tmp_path_factory.mktemp("by_hand_precomputed"))
    return result


def test_the_hand_written_precomputed_calls_cover_exactly_the_precomputed_pathways() -> None:
    assert len(PRECOMPUTED_PATHWAYS) == 30
    assert set(BY_HAND_PRECOMPUTED) == {pid(p) for p in PRECOMPUTED_PATHWAYS}


@pytest.mark.parametrize("p", PRECOMPUTED_PATHWAYS, ids=precomputed_id)
def test_every_precomputed_pathway_equals_metafor_called_by_hand(
    client: TestClient,
    estimates: dict[str, list[dict[str, Any]]],
    by_hand_precomputed: dict[str, dict[str, float | None]],
    p: dict[str, Any],
) -> None:
    summary = run(client, ref(p), estimates[p["metric"]])["summary"]
    want = by_hand_precomputed[pid(p)]
    for key in HAND_KEYS:
        close(summary[key], want[key], key)


ARM_TOO = [p for p in PRECOMPUTED_PATHWAYS if p["outcome"] in (plans.BINARY, plans.CONTINUOUS)]


@pytest.mark.parametrize("p", ARM_TOO, ids=pid)
def test_pooling_escalcs_estimates_gives_the_arm_level_result(
    client: TestClient,
    estimates: dict[str, list[dict[str, Any]]],
    bcg: list[dict[str, Any]],
    normand: list[dict[str, Any]],
    p: dict[str, Any],
) -> None:
    """The same estimates, entered with their standard errors, give what the validated arm-level pathway gives on the
    raw data (#148, #198): no study of dat.bcg has no events in both arms, so drop00 leaves the same studies."""
    arm = run(client, pathway(p["model"], "IV", p["metric"]), bcg if p["outcome"] == plans.BINARY else normand)
    out = run(client, ref(p), estimates[p["metric"]])
    for key in plans.SUMMARY_KEYS:
        close(out["summary"][key], arm["summary"][key], key)
    assert (out["ratio_scale"] is None) == (arm["ratio_scale"] is None)
    for key in arm["ratio_scale"] or {}:
        close(out["ratio_scale"][key], arm["ratio_scale"][key], f"ratio {key}")
    assert [s["study"] for s in out["studies"]] == [s["study"] for s in arm["studies"]]
    assert [s["yi"] for s in out["studies"]] == pytest.approx([s["yi"] for s in arm["studies"]], rel=REL, abs=ABS)
    assert [s["vi"] for s in out["studies"]] == pytest.approx([s["vi"] for s in arm["studies"]], rel=REL, abs=ABS)


@pytest.mark.parametrize("analysis", ["cumulative", "leave-one-out"])
@pytest.mark.parametrize(("model", "metric"), [(plans.RANDOM, "HR"), (plans.COMMON, "IRR"), (plans.RANDOM, "RD")])
def test_precomputed_cumulative_and_leave_one_out_equal_metafor(
    client: TestClient,
    estimates: dict[str, list[dict[str, Any]]],
    tmp_path: Path,
    model: str,
    metric: str,
    analysis: str,
) -> None:
    rows = estimates[metric]
    out = run(client, pathway(model, "IV", metric, plans.PRECOMPUTED), rows, analysis_type=analysis)
    assert len(out["steps"]) == len(rows)
    assert_matches_r(out, tmp_path)


@pytest.mark.parametrize("estimator", ["DL", "PM", "SJ"])
@pytest.mark.parametrize("interval", ["z", "knha"])
def test_precomputed_estimators_and_intervals_equal_metafor(
    client: TestClient, estimates: dict[str, list[dict[str, Any]]], tmp_path: Path, estimator: str, interval: str
) -> None:
    options = {"estimator": estimator, "interval": interval, "level": 90}
    out = run(client, pathway(plans.RANDOM, "IV", "IRD", plans.PRECOMPUTED), estimates["IRD"], options=options)
    assert out["options"] == options
    assert_matches_r(out, tmp_path)


# ---- published values for the precomputed pathways (#199): five Casebook examples ------------------------------------
#
# Owner's choice (#199): data sets that come as estimates, plus dat.hart1999's rates through escalc(). Each page prints
# its results rounded (2 or 4 decimals, as each entry's `places` says), compared to half a unit in the last place.
# Where metadat gives variances, the CSV holds sqrt(vi) to 10 decimals: at 6, Bangert-Drowns' Q is 107.1060 against
# the printed 107.1061, and the tolerance is not loosened for it (owner, #199). dat.steurer2006's page pools with the
# meta package under RevMan 5's settings, a common-effect inverse-variance model, which is rma(method = "EE").
# The other metrics have no such page and are checked against metafor only (above).

PRECOMPUTED_EXAMPLES = {
    "steurer2006": "HR",
    "bangertdrowns2004": "SMD_G",
    "michael2013": "MD",
    "hart1999_irr": "IRR",
    "hart1999_ird": "IRD",
}
# each example's rows as R builds them from metadat: the printed log HRs and SEs, or each estimate with the square
# root of its variance to 10 decimals
PRECOMPUTED_EXAMPLES_R = {
    "steurer2006": "local({ s <- metadat::dat.steurer2006; data.frame(study = paste(s$author, s$year), yi = s$lnHR,"
    " sei = s$selnHR) })",
    "bangertdrowns2004": "local({ s <- metadat::dat.bangertdrowns2004; data.frame(study = paste(s$id, s$author,"
    " s$year), yi = s$yi, sei = round(sqrt(s$vi), 10)) })",
    "michael2013": "local({ s <- metadat::dat.michael2013; data.frame(study = s$Study, yi = s$yi,"
    " sei = round(sqrt(s$vi), 10)) })",
    **{
        f"hart1999_{measure.lower()}": f"local({{ s <- metadat::dat.hart1999; {ESTIMATES_R[measure]} -> e;"
        " data.frame(study = s$study, yi = round(as.numeric(e$yi), 10), sei = round(sqrt(as.numeric(e$vi)), 10)) })"
        for measure in ("IRR", "IRD")
    },
}


@pytest.fixture(scope="module")
def precomputed_examples(tmp_path_factory: pytest.TempPathFactory) -> dict[str, list[dict[str, Any]]]:
    """Each precomputed example's rows as R builds them from metadat, from one Rscript run."""
    parts = ",\n".join(f"  {json.dumps(key)} = {code}" for key, code in PRECOMPUTED_EXAMPLES_R.items())
    code = (
        "suppressPackageStartupMessages(library(metafor))\nout <- list(\n"
        + parts
        + "\n)\ncat(jsonlite::toJSON(out, dataframe = 'rows', digits = NA))\n"
    )
    found: dict[str, list[dict[str, Any]]] = rscript(code, tmp_path_factory.mktemp("precomputed_examples"))
    return found


@pytest.mark.parametrize("example_id", list(PRECOMPUTED_EXAMPLES))
def test_each_precomputed_example_is_its_metadat_data_set(
    precomputed_examples: dict[str, list[dict[str, Any]]], example_id: str
) -> None:
    """The example file holds exactly the rows R builds from metadat: same labels, same order, same numbers."""
    studies, want = EXAMPLES.by_id[example_id].studies, precomputed_examples[example_id]
    assert [s["study"] for s in studies] == [w["study"] for w in want]
    for column in ("yi", "sei"):
        assert [s[column] for s in studies] == pytest.approx([w[column] for w in want], rel=1e-12, abs=1e-12)


def run_precomputed_example(client: TestClient, example_id: str) -> tuple[dict[str, Any], Published]:
    example = EXAMPLES.by_id[example_id]
    entry = published_in(example, "IV", PRECOMPUTED_EXAMPLES[example_id])
    out = run_published(client, list(example.studies), entry, plans.PRECOMPUTED)
    assert out["summary"]["k"] == example.count
    return out, entry


def test_hazard_ratio_reproduces_the_steurer_reference_page(client: TestClient) -> None:
    out, entry = run_precomputed_example(client, "steurer2006")
    assert entry.pathway.model == plans.COMMON
    assert_published(out, entry)


def test_hedges_g_reproduces_the_bangertdrowns_reference_page(client: TestClient) -> None:
    out, entry = run_precomputed_example(client, "bangertdrowns2004")
    assert (entry.pathway.model, entry.estimator) == (plans.RANDOM, None)
    assert_published(out, entry)


def test_mean_difference_reproduces_the_michael_reference_page(client: TestClient) -> None:
    out, entry = run_precomputed_example(client, "michael2013")
    assert (entry.pathway.model, entry.estimator) == (plans.RANDOM, None)
    assert_published(out, entry)


def test_rate_ratio_reproduces_the_hart_reference_page(client: TestClient) -> None:
    out, entry = run_precomputed_example(client, "hart1999_irr")
    assert (entry.pathway.model, entry.estimator) == (plans.RANDOM, None)
    assert_published(out, entry)


def test_rate_difference_reproduces_the_hart_reference_page(client: TestClient) -> None:
    out, entry = run_precomputed_example(client, "hart1999_ird")
    assert (entry.pathway.model, entry.estimator) == (plans.RANDOM, None)
    assert_published(out, entry)


def test_every_published_value_in_the_precomputed_examples_is_checked() -> None:
    for example_id, metric in PRECOMPUTED_EXAMPLES.items():
        example = EXAMPLES.by_id[example_id]
        assert [(e.pathway.method, e.pathway.metric) for e in example.published] == [("IV", metric)], example_id
        assert all(e.level == 95 for e in example.published)


# ---- failures --------------------------------------------------------------------------------------------------------


def test_a_failure_inside_metafor_is_an_analysis_error(client: TestClient) -> None:
    # every study has no events in either arm: nothing is left to pool for a ratio
    rows = [{"study": f"S{i}", "ai": 0, "n1i": 20, "ci": 0, "n2i": 20} for i in range(3)]
    response = client.post(RUN, json={"pathway": pathway(plans.COMMON, "IV", "OR"), "data": rows})
    assert response.status_code == 422
    assert response.json()["code"] == "analysis_failed"
