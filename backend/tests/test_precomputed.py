"""The two-group pathways with each study's estimate and standard error already computed (#199; decision 0023),
without R: the column spec, the upload check, the plan, the R code shown, the ratio scale, the interpretation
sentences and the funnel.

The numbers are tested against R in test_validation.py.
"""

import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app import csv_import, data_spec, plans
from app.config import Settings
from app.errors import ApiError
from app.examples import _fits
from app.interpretation import Labels, sentence
from app.main import create_app, get_r_service
from app.r_service import RService

from .support import PRECOMPUTED_DATA, PRECOMPUTED_PATHWAYS, pathway

SPECS = data_spec.TWO_GROUP_PRECOMPUTED
RUN = "/api/v1/meta-analysis/run"
RATIOS = ("OR", "RR", "ROM", "IRR", "HR", "POR")


def estimates(model: str, metric: str) -> dict[str, str]:
    return pathway(model, "IV", metric, plans.PRECOMPUTED)


class Answer:
    """Stands in for the R service: records each plan and answers with one canned result."""

    def __init__(self) -> None:
        self.plans: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.plans.append(json.loads(request.content)["plan"])
        summary = dict.fromkeys(plans.SUMMARY_KEYS)
        summary.update(estimate=-0.2, ci_lower=-0.4, ci_upper=0.0, pi_lower=-0.6, pi_upper=0.2, k=3)
        studies = [{"study": s["study"], "yi": s["yi"], "vi": s["sei"] ** 2, "weight": 33.3, "used": True}
                   for s in PRECOMPUTED_DATA]  # fmt: skip
        return httpx.Response(200, json={"success": True, "results": {"summary": summary, "studies": studies}})


def client(spec: Path, answer: Answer | None = None) -> TestClient:
    app = create_app(Settings(spec_dir=spec, r_service_url="http://r"))
    service = RService("http://r", transport=httpx.MockTransport(answer or Answer()))
    app.dependency_overrides[get_r_service] = lambda: service
    return TestClient(app)


def errors(rows: list[dict[str, Any]], spec: data_spec.DataSpec) -> dict[str, str]:
    with pytest.raises(ApiError) as caught:
        data_spec.check_data(rows, spec)
    return {f.path: f.message for f in caught.value.body.fields}


# ---- the column spec -----------------------------------------------------------------------------------------------


def test_every_precomputed_metric_has_its_own_table() -> None:
    assert set(SPECS) == {m for ms in plans.PRECOMPUTED_METRICS.values() for m in ms}
    for metric, spec in SPECS.items():
        assert [c.name for c in spec.columns] == ["study", "yi", "sei"]
        assert [c.kind for c in spec.columns] == ["label", "estimate", "se"]
        assert spec.metric == metric
        assert data_spec.SPECS[f"two_group_precomputed_{metric.lower()}"] == spec


@pytest.mark.parametrize("metric", RATIOS)
def test_a_ratio_is_entered_as_its_natural_log(metric: str) -> None:
    # Cochrane Handbook 10.3.3 and 6.3.2: generic inverse-variance data for a ratio are its log and that log's SE
    yi, sei = SPECS[metric].columns[1:]
    assert yi.label.startswith("Log ")
    assert yi.description.startswith("The natural log of the study's ") and "(not the ratio itself)" in yi.description
    assert sei.description.startswith("The standard error of the log ") and "(not of the ratio)" in sei.description


def test_each_difference_says_what_it_holds() -> None:
    assert "as a proportion (0.05 is 5 percentage points)" in SPECS["RD"].columns[1].description
    assert "in the outcome's own units" in SPECS["MD"].columns[1].description
    assert "Hedges' g (with the small-sample correction)" in SPECS["SMD_G"].columns[1].description
    assert "Cohen's d (without the small-sample correction)" in SPECS["SMD_D"].columns[1].description
    assert "the same unit (such as person-years) for every study" in SPECS["IRD"].columns[1].description
    for metric in ("RD", "AS", "MD", "SMD_G", "SMD_D", "SMDH", "SMD1", "IRD", "IRSD"):
        assert "treatment minus control" in SPECS[metric].columns[1].description
        assert SPECS[metric].columns[2].description == "The standard error of the study's estimate, on the same scale"


def test_smdh_and_smd1_divide_the_mean_difference() -> None:
    # #211 audit, finding 1: each divides the difference in means by a standard deviation, once
    for metric in ("SMDH", "SMD1"):
        assert SPECS[metric].columns[1].description.startswith("The study's mean difference, treatment minus control,")


def test_the_templates_are_first_studies_of_published_data() -> None:
    # escalc() on dat.bcg (Aronson 1948), dat.normand1999 (Edinburgh) and dat.hart1999 (AFASAK), rounded to 4
    # decimals; dat.steurer2006 prints the log HR and its SE; POR reuses the BCG log odds ratio (#199, #209)
    rows = {metric: data_spec.template_csv(spec).splitlines() for metric, spec in SPECS.items()}
    assert all(lines[0] == "study,yi,sei" for lines in rows.values())
    assert {metric: lines[1] for metric, lines in rows.items()} == {
        "OR": "Aronson 1948,-0.9387,0.5976",
        "RR": "Aronson 1948,-0.8893,0.5706",
        "RD": "Aronson 1948,-0.0466,0.0279",
        "AS": "Aronson 1948,-0.1038,0.0619",
        "MD": "Edinburgh,-20,6.3646",
        "SMD_G": "Edinburgh,-0.3552,0.1143",
        "SMD_D": "Edinburgh,-0.3560,0.1143",
        "SMDH": "Edinburgh,-0.3553,0.1147",
        "SMD1": "Edinburgh,-0.3110,0.1148",
        "ROM": "Edinburgh,-0.3101,0.0968",
        "IRR": "AFASAK,-0.7842,0.4047",
        "IRD": "AFASAK,-0.0259,0.0131",
        "IRSD": "AFASAK,-0.0709,0.0351",
        "HR": "FCG on CLL 1996,-0.5920,0.3450",
        "POR": "Aronson 1948,-0.9387,0.5976",
    }


def test_the_rules_say_what_is_checked() -> None:
    assert SPECS["HR"].rules == (
        "At least 2 and at most 2000 studies, one per row.",
        "`study` is a label, different on every row.",
        "`yi` is a number, written with a dot for decimals.",
        "`sei` is a number above 0.",
        "Other columns are ignored.",
    )
    assert all(spec.rules == SPECS["HR"].rules for spec in SPECS.values())


def test_estimates_may_be_negative_and_standard_errors_must_be_above_zero() -> None:
    rows = [
        {"study": "A", "yi": -2.5, "sei": 0.4},
        {"study": "B", "yi": 0, "sei": 0},
        {"study": "C", "yi": "big", "sei": -1},
        {"study": "D", "yi": float("nan"), "sei": True},
    ]
    assert errors(rows, SPECS["OR"]) == {
        "data.1.sei": "Must be above 0.",
        "data.2.yi": "Must be a number.",
        "data.2.sei": "Must be above 0.",
        "data.3.yi": "Must be a number.",
        "data.3.sei": "Must be a number.",
    }
    columns = data_spec.check_data(rows[:1] + [{"study": "B", "yi": 0, "sei": 1e-3}], SPECS["OR"])
    assert columns == {"study": ["A", "B"], "yi": [-2.5, 0], "sei": [0.4, 1e-3]}


def test_the_spec_follows_the_datatype_and_the_metric() -> None:
    for p in PRECOMPUTED_PATHWAYS:
        assert (
            plans.data_spec(plans.PathwayRef.model_validate(estimates(p["model"], p["metric"]))) is SPECS[p["metric"]]
        )
    arm = plans.PathwayRef.model_validate(pathway(plans.COMMON, "IV", "OR"))
    assert plans.data_spec(arm) == data_spec.TWO_GROUP_BINARY


def test_a_table_of_estimates_fits_only_its_own_metric() -> None:
    # every metric's table has the same columns; an HR example must not be offered for the odds ratio (Casebook)
    rows = [{"study": "A", "yi": -0.592, "sei": 0.345}, {"study": "B", "yi": -0.0791, "sei": 0.0787}]
    fitting = [metric for metric, spec in SPECS.items() if _fits(spec, SPECS["HR"], rows)]
    assert fitting == ["HR"]
    assert not _fits(data_spec.TWO_GROUP_BINARY, SPECS["OR"], rows)


# ---- the upload --------------------------------------------------------------------------------------------------


def test_a_csv_reads_estimates_and_standard_errors() -> None:
    text = "study,yi,sei,note\nA,-0.592,0.345,Cox\nB,1e-2,.0787,\n"
    studies, ignored = csv_import.read(text, SPECS["HR"])
    assert studies == [{"study": "A", "yi": -0.592, "sei": 0.345}, {"study": "B", "yi": 0.01, "sei": 0.0787}]
    assert ignored == ["note"]


def test_a_decimal_comma_is_refused_not_guessed() -> None:
    text = "study;yi;sei\nA;-0,592;0.345\nB;0.1;0.2\n"
    with pytest.raises(ApiError) as caught:
        csv_import.read(text, SPECS["HR"])
    fields = {f.path: f.message for f in caught.value.body.fields}
    assert fields == {
        "data.0.yi": "Row 2 (A), column yi: Must be a number written with a dot for decimals and without thousands"
        " separators."
    }


def test_an_arm_level_table_is_refused_for_precomputed_estimates(runnable_spec: Path) -> None:
    rows = [{"study": "A", "ai": 4, "n1i": 123, "ci": 11, "n2i": 139}, {"study": "B", "ai": 1, "n1i": 9, "ci": 2}]
    response = client(runnable_spec).post(RUN, json={"pathway": estimates(plans.COMMON, "OR"), "data": rows})
    assert response.status_code == 422
    assert {f["path"] for f in response.json()["fields"]} == {"data.0.yi", "data.0.sei", "data.1.yi", "data.1.sei"}


# ---- /run ----------------------------------------------------------------------------------------------------------


def test_the_code_shown_pools_the_estimates_with_their_standard_errors(runnable_spec: Path) -> None:
    body = {"pathway": estimates(plans.RANDOM, "HR"), "data": PRECOMPUTED_DATA}
    out = client(runnable_spec).post(RUN, json=body).json()
    code = out["r_code"]
    assert "escalc" not in code
    assert '  study = c("A", "B", "C"),\n  yi = c(-0.592, -0.0791, 0.163),\n  sei = c(0.345, 0.0787, 0.312),' in code
    assert (
        'fit <- rma.uni(yi = yi, sei = sei, slab = study, method = "REML", test = "z", level = 95.0, data = dat)'
        in code
    )
    assert 'ce <- rma.uni(yi = yi, sei = sei, slab = study, method = "EE", test = "z", level = 95.0' in code


def test_options_reach_a_precomputed_plan(runnable_spec: Path) -> None:
    answer = Answer()
    options = {"estimator": "PM", "interval": "knha", "level": 90}
    body = {"pathway": estimates(plans.RANDOM, "MD"), "data": PRECOMPUTED_DATA, "options": options}
    out = client(runnable_spec, answer).post(RUN, json=body).json()
    args = answer.plans[0]["model"]["args"]
    assert (args["method"], args["test"], args["level"]) == ("PM", "knha", 90)
    assert out["options"] == options


@pytest.mark.parametrize("metric", RATIOS)
def test_a_ratio_is_also_given_as_a_ratio(runnable_spec: Path, metric: str) -> None:
    body = {"pathway": estimates(plans.COMMON, metric), "data": PRECOMPUTED_DATA}
    out = client(runnable_spec).post(RUN, json=body).json()
    assert out["ratio_scale"]["estimate"] == pytest.approx(0.8187307530779818)
    assert "pred <- predict(fit, transf = exp)" in out["r_code"]
    assert out["funnel"]["log_scale"] is True
    shown = "was 0.82 (95% CI" if metric == "POR" else "0.82 times"
    assert shown in out["interpretation"]["text"]


@pytest.mark.parametrize("metric", ["RD", "AS", "MD", "SMD_G", "SMD_D", "SMDH", "SMD1", "IRD", "IRSD"])
def test_a_difference_stays_on_its_own_scale(runnable_spec: Path, metric: str) -> None:
    body = {"pathway": estimates(plans.COMMON, metric), "data": PRECOMPUTED_DATA}
    out = client(runnable_spec).post(RUN, json=body).json()
    assert out["ratio_scale"] is None
    assert "predict" not in out["r_code"]
    assert out["funnel"]["log_scale"] is False


def test_the_odds_caveat_is_for_odds_ratios_only(runnable_spec: Path) -> None:
    # Cochrane Handbook Table 13.3.b names odds ratios, not proportional odds ratios (owner, #211 audit finding 4)
    for metric, caveat in (("OR", True), ("POR", False), ("HR", False)):
        body = {"pathway": estimates(plans.COMMON, metric), "data": PRECOMPUTED_DATA}
        caption = client(runnable_spec).post(RUN, json=body).json()["funnel"]["caption"]
        assert ("For odds ratios" in caption) == caveat, metric


def test_the_workbench_reads_the_same_metrics_as_ratios() -> None:
    # frontend/src/workbench/numbers.ts keeps its own copy of plans.RATIOS (#210; #211 audit finding 5)
    numbers = Path(__file__).parents[2] / "frontend" / "src" / "workbench" / "numbers.ts"
    found = re.search(r"^const RATIOS = \[([^\]]*)\];$", numbers.read_text(encoding="utf-8"), re.MULTILINE)
    assert found is not None
    assert tuple(json.loads(f"[{found.group(1)}]")) == plans.RATIOS


def test_an_estimator_is_refused_for_a_common_effect(runnable_spec: Path) -> None:
    body = {"pathway": estimates(plans.COMMON, "HR"), "data": PRECOMPUTED_DATA, "options": {"estimator": "DL"}}
    response = client(runnable_spec).post(RUN, json=body)
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_option"


# ---- the sentences -------------------------------------------------------------------------------------------------


def say(metric: str, values: Any, model: str = plans.COMMON, labels: Labels | None = None) -> Any:
    estimate, lower, upper = values
    return sentence(
        metric=metric, model=model, k=4, level=95.0, estimate=estimate, lower=lower, upper=upper, labels=labels
    )


def sources(out: Any) -> list[tuple[str, str]]:
    return [(s.key, s.section) for s in out.sources]


def test_the_hazard_ratio_reads_at_any_given_time() -> None:
    out = say("HR", (0.81, 0.70, 0.94), labels=Labels(outcome="death", treatment="purine analogue", control=None))
    assert out.text == (
        "Assuming one effect shared by all 4 studies, the hazard of death in the purine analogue groups was 0.81 times"
        " the hazard in the control groups (95% CI 0.70 to 0.94): at any given time, how many times as likely a"
        " participant in the purine analogue groups was to have the event as one in the control groups. This assumes"
        " the ratio stays the same throughout follow-up (proportional hazards)."
    )
    assert sources(out) == [("CH-6", "6.8.1"), ("CH-10", "10.9"), ("CH-10", "10.3.1")]


def test_the_rate_ratio_reads_as_a_multiple() -> None:
    out = say("IRR", (0.46, 0.28, 0.76), plans.RANDOM, Labels(outcome="stroke", treatment="warfarin", control=None))
    assert out.text == (
        "On average across the 4 studies, the rate of stroke in the warfarin groups was 0.46 times the rate in the"
        " control groups (95% CI 0.28 to 0.76). A rate is events per unit of person-time, and assumes the risk of an"
        " event is the same for every participant and over time. This is the average of effects that may differ"
        " between studies, not one shared effect."
    )
    assert sources(out)[:2] == [("CH-6", "6.7.1"), ("CH-10", "10.8")]


def test_the_rate_difference_is_in_the_units_entered() -> None:
    out = say("IRD", (-0.0123, -0.0201, -0.0045))
    assert out.text == (
        "Assuming one effect shared by all 4 studies, the difference in the rate between the treatment and control"
        " groups was −0.0123 (95% CI −0.0201 to −0.0045) events per unit of person-time, in the unit the studies'"
        " estimates were entered in. Positive means a higher rate in the treatment groups. A rate assumes the risk"
        " of an event is the same for every participant and over time."
    )
    assert sources(out)[:2] == [("CH-6", "6.7.1"), ("CH-10", "10.8")]


def test_the_square_root_rate_difference_has_no_direct_reading() -> None:
    out = say("IRSD", (-0.051, -0.083, -0.019))
    assert "was −0.051 (95% CI −0.083 to −0.019)" in out.text
    assert "the value itself is not a rate." in out.text
    assert sources(out) == [("MF-escalc", 'measure "IRSD"'), ("CH-10", "10.3.1")]


def test_the_proportional_odds_ratio_states_its_assumption() -> None:
    out = say("POR", (0.72, 0.58, 0.89))
    assert out.text == (
        "Assuming one effect shared by all 4 studies, the proportional odds ratio between the treatment and control"
        " groups was 0.72 (95% CI 0.58 to 0.89). It is the odds of being above rather than below a cut-point of the"
        " ordered scale in the treatment groups, as a multiple of those odds in the control groups, assumed the same"
        " wherever the scale is cut (proportional odds). Which end of the scale counts as above follows how the"
        " studies set up their models."
    )
    assert sources(out)[:2] == [("CH-6", "6.6.1"), ("CH-10", "10.7")]


@pytest.mark.parametrize("metric", ["IRR", "IRD", "IRSD", "HR", "POR"])
def test_no_new_sentence_claims_significance_or_causation(metric: str) -> None:
    text = say(metric, (0.5, 0.4, 0.6)).text.lower()
    assert "significan" not in text and "caused" not in text and "because" not in text
