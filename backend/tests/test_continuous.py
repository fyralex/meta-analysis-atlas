"""The two-group continuous pathways (#198; decision 0022), without R: the column spec, the upload check, the plan,
the R code shown, the ratio-of-means scale, the interpretation sentence and the funnel's caption.

The numbers are tested against R in test_validation.py.
"""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app import csv_import, data_spec, plans
from app.config import Settings
from app.errors import ApiError
from app.interpretation import Labels, sentence
from app.main import create_app, get_r_service
from app.r_service import RService

from .support import CONTINUOUS_DATA, pathway

SPEC = data_spec.TWO_GROUP_CONTINUOUS
POSITIVE = data_spec.TWO_GROUP_CONTINUOUS_POSITIVE
COLUMNS = ["study", "m1i", "sd1i", "n1i", "m2i", "sd2i", "n2i"]
RUN = "/api/v1/meta-analysis/run"


class Answer:
    """Stands in for the R service: records each plan and answers with one canned result."""

    def __init__(self) -> None:
        self.plans: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.plans.append(json.loads(request.content)["plan"])
        summary = dict.fromkeys(plans.SUMMARY_KEYS)
        summary.update(estimate=0.2, ci_lower=0.1, ci_upper=0.3, pi_lower=0.05, pi_upper=0.35, k=3)
        studies = [{"study": s["study"], "yi": 0.2, "vi": 0.01, "weight": 33.3, "used": True} for s in CONTINUOUS_DATA]
        return httpx.Response(200, json={"success": True, "results": {"summary": summary, "studies": studies}})


def client(spec: Path, answer: Answer | None = None) -> TestClient:
    app = create_app(Settings(spec_dir=spec, r_service_url="http://r"))
    service = RService("http://r", transport=httpx.MockTransport(answer or Answer()))
    app.dependency_overrides[get_r_service] = lambda: service
    return TestClient(app)


def errors(rows: list[dict[str, Any]], spec: data_spec.DataSpec = SPEC) -> dict[str, str]:
    with pytest.raises(ApiError) as caught:
        data_spec.check_data(rows, spec)
    return {f.path: f.message for f in caught.value.body.fields}


# ---- the column spec -----------------------------------------------------------------------------------------------


def test_the_template_is_the_first_normand_study() -> None:
    # metadat's dat.normand1999, study 1 (Edinburgh): n1i 155, m1i 55, sd1i 47, n2i 156, m2i 75, sd2i 64
    assert [c.name for c in SPEC.columns] == COLUMNS
    assert {c.name: c.example for c in SPEC.columns} == {
        "study": "Edinburgh",
        "m1i": "55",
        "sd1i": "47",
        "n1i": "155",
        "m2i": "75",
        "sd2i": "64",
        "n2i": "156",
    }
    assert data_spec.template_csv(SPEC).splitlines() == [",".join(COLUMNS), "Edinburgh,55,47,155,75,64,156"]


def test_the_rules_say_what_is_checked() -> None:
    assert SPEC.rules == (
        "At least 2 and at most 2000 studies, one per row.",
        "`study` is a label, different on every row.",
        "`n1i`, `n2i` are whole numbers, at least 2.",
        "`m1i`, `m2i` are numbers, written with a dot for decimals.",
        "`sd1i`, `sd2i` are numbers above 0.",
        "Other columns are ignored.",
    )
    assert "`m1i`, `m2i` are numbers above 0." in POSITIVE.rules
    assert not any("written with a dot" in rule for rule in POSITIVE.rules)


def test_the_binary_rules_are_unchanged() -> None:
    assert data_spec.TWO_GROUP_BINARY.rules == (
        "At least 2 and at most 2000 studies, one per row.",
        "`study` is a label, different on every row.",
        "`ai`, `n1i`, `ci`, `n2i` are whole numbers, not negative.",
        "`ai` is between 0 and `n1i`.",
        "`ci` is between 0 and `n2i`.",
        "`n1i` is at least 1.",
        "`n2i` is at least 1.",
        "Other columns are ignored.",
    )


def test_means_may_be_negative_or_decimal_and_are_kept_as_given() -> None:
    rows = [dict(CONTINUOUS_DATA[0]), {**CONTINUOUS_DATA[1], "m1i": -2.5, "m2i": 0}]
    columns = data_spec.check_data(rows, SPEC)
    assert columns["m1i"] == [55, -2.5] and columns["m2i"] == [75, 0]
    assert columns["n1i"] == [155, 31]


def test_each_value_is_checked_with_its_path() -> None:
    first, second = CONTINUOUS_DATA[0], CONTINUOUS_DATA[1]
    rows = [
        {**first, "sd1i": 0, "m1i": "high", "n2i": 1},
        {**second, "sd2i": -3, "n1i": 2.5, "m2i": True, "sd1i": float("inf")},
    ]
    assert errors(rows) == {
        "data.0.m1i": "Must be a number.",
        "data.0.sd1i": "Must be above 0.",
        "data.0.n2i": "Must be at least 2.",
        "data.1.sd1i": "Must be a number.",
        "data.1.n1i": "Must be a whole number.",
        "data.1.m2i": "Must be a number.",
        "data.1.sd2i": "Must be above 0.",
    }


def test_a_ratio_of_means_needs_means_above_zero() -> None:
    rows = [{**CONTINUOUS_DATA[0], "m1i": 0}, {**CONTINUOUS_DATA[1], "m2i": -1.5}]
    assert errors(rows, POSITIVE) == {"data.0.m1i": "Must be above 0.", "data.1.m2i": "Must be above 0."}
    data_spec.check_data(rows, SPEC)  # the same rows are fine for a difference


def test_the_spec_follows_the_metric() -> None:
    for metric, expected in [("MD", SPEC), ("SMD_G", SPEC), ("SMD1", SPEC), ("ROM", POSITIVE)]:
        ref = plans.PathwayRef.model_validate(pathway(plans.RANDOM, "IV", metric))
        assert plans.data_spec(ref) == expected


# ---- the upload --------------------------------------------------------------------------------------------------


def test_a_csv_reads_decimal_means_and_sds() -> None:
    text = "study,m1i,sd1i,n1i,m2i,sd2i,n2i\nA,2.500,0.75,20,-1.25,1e1,21\nB,3,1,10,3,1,10\n"
    studies, ignored = csv_import.read(text, SPEC)
    assert studies[0] == {"study": "A", "m1i": 2.5, "sd1i": 0.75, "n1i": 20, "m2i": -1.25, "sd2i": 10.0, "n2i": 21}
    assert ignored == []


def test_a_decimal_comma_is_refused_not_guessed() -> None:
    text = "study;m1i;sd1i;n1i;m2i;sd2i;n2i\nA;2,5;1;20;3;1;21\nB;3;1;10;3;1;10\n"
    with pytest.raises(ApiError) as caught:
        csv_import.read(text, SPEC)
    fields = {f.path: f.message for f in caught.value.body.fields}
    assert fields == {
        "data.0.m1i": "Row 2 (A), column m1i: Must be a number written with a dot for decimals and without thousands"
        " separators."
    }


# ---- /run ----------------------------------------------------------------------------------------------------------


def test_cohens_d_turns_off_the_correction_in_the_code_shown(runnable_spec: Path) -> None:
    body = {"pathway": pathway(plans.COMMON, "IV", "SMD_D"), "data": CONTINUOUS_DATA}
    out = client(runnable_spec).post(RUN, json=body).json()
    assert (
        'dat <- escalc(measure = "SMD", correct = FALSE, m1i = m1i, sd1i = sd1i, n1i = n1i, m2i = m2i, sd2i = sd2i,'
        " n2i = n2i, slab = study, data = dat)" in out["r_code"]
    )
    assert "  m1i = c(55, 27.5, 64)," in out["r_code"]
    assert out["ratio_scale"] is None


@pytest.mark.parametrize("metric", ["MD", "SMD_G", "SMDH", "SMD1", "ROM"])
def test_the_other_metrics_use_metafors_defaults(runnable_spec: Path, metric: str) -> None:
    answer = Answer()
    body = {"pathway": pathway(plans.RANDOM, "IV", metric), "data": CONTINUOUS_DATA}
    out = client(runnable_spec, answer).post(RUN, json=body).json()
    measure = plans.CONTINUOUS_MEASURES[metric]["measure"]
    assert f'dat <- escalc(measure = "{measure}", m1i = m1i,' in out["r_code"]
    assert "correct" not in out["r_code"] and "vtype" not in out["r_code"]
    assert answer.plans[0]["effect"]["args"]["measure"] == measure


def test_a_ratio_of_means_is_also_given_as_a_ratio(runnable_spec: Path) -> None:
    body = {"pathway": pathway(plans.RANDOM, "IV", "ROM"), "data": CONTINUOUS_DATA}
    out = client(runnable_spec).post(RUN, json=body).json()
    assert out["ratio_scale"]["estimate"] == pytest.approx(1.2214027581601699)
    assert out["ratio_scale"]["pi_upper"] == pytest.approx(1.4190675485932571)
    assert "pred <- predict(fit, transf = exp)" in out["r_code"]
    assert out["funnel"]["log_scale"] is True
    assert "1.22 times the mean in the control groups" in out["interpretation"]["text"]


def test_a_ratio_of_means_with_a_mean_of_zero_is_refused(runnable_spec: Path) -> None:
    rows = [{**CONTINUOUS_DATA[0], "m2i": 0}, *CONTINUOUS_DATA[1:]]
    response = client(runnable_spec).post(RUN, json={"pathway": pathway(plans.COMMON, "IV", "ROM"), "data": rows})
    assert response.status_code == 422
    assert response.json()["fields"] == [{"path": "data.0.m2i", "message": "Must be above 0."}]


def test_a_binary_table_is_refused_for_a_continuous_pathway(runnable_spec: Path) -> None:
    rows = [
        {"study": "A", "ai": 4, "n1i": 123, "ci": 11, "n2i": 139},
        {"study": "B", "ai": 1, "n1i": 9, "ci": 2, "n2i": 9},
    ]
    response = client(runnable_spec).post(RUN, json={"pathway": pathway(plans.COMMON, "IV", "MD"), "data": rows})
    assert response.status_code == 422
    assert {f["path"] for f in response.json()["fields"]} >= {"data.0.m1i", "data.0.sd1i", "data.0.m2i", "data.0.sd2i"}


# ---- the sentence --------------------------------------------------------------------------------------------------


def say(
    metric: str, model: str = plans.COMMON, labels: Labels | None = None, values: Any = (-0.54, -1.14, 0.07)
) -> Any:
    estimate, lower, upper = values
    return sentence(
        metric=metric, model=model, k=9, level=95.0, estimate=estimate, lower=lower, upper=upper, labels=labels
    )


def test_the_mean_difference_is_in_the_outcomes_own_units() -> None:
    out = say("MD", values=(-15.1062, -34.8, 4.59))
    assert out.text == (
        "Assuming one effect shared by all 9 studies, the mean difference between the treatment and control groups"
        " was −15.11 (95% CI −34.80 to 4.59), in the outcome's own units. Positive means a higher mean in the treatment"
        " groups."
    )
    assert [(s.key, s.section) for s in out.sources] == [("CH-6", "6.5.1.1"), ("CH-10", "10.3.1")]


def test_the_mean_difference_shows_small_values() -> None:
    assert "was 0.0123 (95% CI 0.0010 to 0.0236)" in say("MD", values=(0.01234, 0.001, 0.02356)).text


def test_hedges_g_reads_in_standard_deviations() -> None:
    labels = Labels(outcome="length of stay", treatment="specialist care", control="routine care")
    out = say("SMD_G", plans.RANDOM, labels)
    assert out.text == (
        "On average across the 9 studies, the standardized mean difference of length of stay between the specialist"
        " care and routine care groups was −0.54 (95% CI −1.14 to 0.07). It is the difference in means divided by a"
        " standard deviation, so it is in standard deviations, not in the outcome's own units. Positive means a higher"
        " mean in the specialist care groups. This is Hedges' g: the pooled standard deviation of the two groups,"
        " with a correction for the bias that makes small studies overstate the size of the difference. This is the"
        " average of effects that may differ between studies, not one shared effect."
    )
    assert [(s.key, s.section) for s in out.sources][:2] == [("CH-6", "6.5.1.2"), ("MF-escalc", 'measure "SMD"')]


@pytest.mark.parametrize(
    ("metric", "words"),
    [
        ("SMD_D", "This is Cohen's d"),
        ("SMDH", "the square root of the average of the two groups' variances"),
        ("SMD1", "The standard deviation is that of the control groups alone, as in Glass's delta"),
    ],
)
def test_each_standardized_difference_says_what_sets_it_apart(metric: str, words: str) -> None:
    out = say(metric)
    assert words in out.text
    # every one but Cohen's d is corrected for small-sample bias by escalc's default (decision 0022)
    assert ("with a correction for the bias" in out.text) == (metric != "SMD_D")
    assert ("MF-escalc", plans_section(metric)) in [(s.key, s.section) for s in out.sources]


def plans_section(metric: str) -> str:
    return {"SMD_D": 'measure "SMD", correct=FALSE', "SMDH": 'measure "SMDH"', "SMD1": 'measure "SMD1"'}[metric]


def test_no_sentence_labels_an_smd_small_or_large() -> None:
    for metric in ("SMD_G", "SMD_D", "SMDH", "SMD1"):
        text = say(metric).text.lower()
        assert not any(word in text for word in ("small effect", "moderate", "large effect", "medium"))


def test_the_ratio_of_means_reads_as_a_multiple() -> None:
    out = say("ROM", labels=Labels(outcome="biomass", treatment=None, control=None), values=(1.232, 1.219, 1.245))
    assert out.text.startswith(
        "Assuming one effect shared by all 9 studies, the mean of biomass in the treatment groups was 1.23 times the"
        " mean in the control groups (95% CI 1.22 to 1.25). A ratio of means suits outcomes that can only be positive."
    )
    assert [(s.key, s.section) for s in out.sources][:2] == [("CH-6", "6.5.1.3"), ("MF-escalc", 'measure "ROM"')]
