"""From a pathway, an analysis type and options to an R service plan (decision 0018; defaults in decision 0019).

Scope: the interventional, two-group pathways with arm-level data and a binary outcome (#148; 12 pathways) or a
continuous one (#198; 12 pathways, decision 0022), and those with each study's estimate and standard error already
computed (#199; 30 pathways, decision 0023). The map decides which pathways exist and which are runnable; this module
only knows how to build a plan for these, and says so for any other.

The R code shown with a result is rendered from the same plan the service runs, so it can't differ from what ran.
It is only shown: nothing here or in the service evaluates it.
"""

import json
import math
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .data_spec import (
    TWO_GROUP_BINARY,
    TWO_GROUP_CONTINUOUS,
    TWO_GROUP_CONTINUOUS_POSITIVE,
    TWO_GROUP_PRECOMPUTED,
    DataSpec,
    check_data,
)
from .errors import ApiError, FieldError
from .funnel import Funnel, funnel
from .interpretation import Interpretation, Labels, sentence

AnalysisType = Literal["standard", "cumulative", "leave-one-out"]
# The twelve estimators of rma.uni's `method` except GENQ and GENQM, which need study weights chosen by the user
# (metafor stops with "Must specify the 'weights' argument"). The request has no place for weights yet.
Estimator = Literal["DL", "HE", "HS", "HSk", "SJ", "ML", "REML", "EB", "PM", "PMM"]
Interval = Literal["z", "knha"]

# the tiers every supported pathway shares
FRAMEWORK = "1. Interventional (effect of an intervention)"
GROUP = "Two groups (pairwise)"
ARM = "Arm-level summary data"
PRECOMPUTED = "Precomputed estimate"
BINARY = "Binary"
CONTINUOUS = "Continuous"
COUNT = "Count / person-time"
TIME_TO_EVENT = "Time-to-event"
ORDINAL = "Ordinal"
COMMON = "Common effect"
RANDOM = "Random effects"

# The escalc arguments for each continuous metric, as the map's exact calls write them (decision 0022: metafor's
# default sampling variances, and its default bias corrections, so Cohen's d is the only one that turns one off)
CONTINUOUS_MEASURES: dict[str, dict[str, Any]] = {
    "MD": {"measure": "MD"},
    "SMD_G": {"measure": "SMD"},
    "SMD_D": {"measure": "SMD", "correct": False},
    "SMDH": {"measure": "SMDH"},
    "SMD1": {"measure": "SMD1"},
    "ROM": {"measure": "ROM"},
}
# Precomputed estimates (decision 0023): each outcome's metrics, all pooled by rma.uni from yi and sei
PRECOMPUTED_METRICS: dict[str, tuple[str, ...]] = {
    BINARY: ("OR", "RR", "RD", "AS"),
    CONTINUOUS: tuple(CONTINUOUS_MEASURES),
    COUNT: ("IRR", "IRD", "IRSD"),
    TIME_TO_EVENT: ("HR",),
    ORDINAL: ("POR",),
}
# (datatype, outcome, model, method) -> the metrics that have a plan; the map's own list is checked against this in
# the tests
SUPPORTED: dict[tuple[str, str, str, str], tuple[str, ...]] = {
    (ARM, BINARY, COMMON, "IV"): ("OR", "RR", "RD", "AS"),
    (ARM, BINARY, RANDOM, "IV"): ("OR", "RR", "RD", "AS"),
    (ARM, BINARY, COMMON, "MH"): ("OR", "RR", "RD"),
    (ARM, BINARY, COMMON, "PETO"): ("PETO",),
    (ARM, CONTINUOUS, COMMON, "IV"): tuple(CONTINUOUS_MEASURES),
    (ARM, CONTINUOUS, RANDOM, "IV"): tuple(CONTINUOUS_MEASURES),
    **{
        (PRECOMPUTED, outcome, model, "IV"): metrics
        for outcome, metrics in PRECOMPUTED_METRICS.items()
        for model in (COMMON, RANDOM)
    },
}
# metrics on the ratio scale: the estimate is a log ratio, and the result also gives it back-transformed
RATIOS = ("OR", "RR", "PETO", "ROM", "IRR", "HR", "POR")
# metrics whose estimates are correlated with their standard errors (Cochrane Handbook Table 13.3.b), for the funnel
ODDS = ("OR", "PETO")
STANDARDIZED = ("SMD_G", "SMD_D", "SMDH", "SMD1")
DEFAULT_LEVEL = 95.0

POST_STEPS: dict[str, str] = {"cumulative": "cumul", "leave-one-out": "leave1out"}
# the analysis types this builder can run; the map's list for the method says which of them are valid
BUILDABLE = ("standard", *POST_STEPS)

SUMMARY_KEYS = (
    "estimate",
    "se",
    "ci_lower",
    "ci_upper",
    "zval",
    "pval",
    "tau2",
    "i2",
    "h2",
    "q",
    "q_pval",
    "q_df",
    "k",
    "pi_lower",
    "pi_upper",
)
BACK_TRANSFORMED = ("estimate", "ci_lower", "ci_upper", "pi_lower", "pi_upper")


class PathwayRef(BaseModel):
    """A pathway as the map writes it: one value for each of the seven tiers."""

    model_config = ConfigDict(extra="forbid")

    framework: str
    group: str
    datatype: str
    outcome: str
    model: str
    method: str
    metric: str


class Options(BaseModel):
    """What a request may choose. Zero-cell handling is not among them (decision 0019)."""

    model_config = ConfigDict(extra="forbid")

    estimator: Estimator | None = Field(None, description="Between-study variance estimator; random effects only.")
    interval: Interval | None = Field(
        None, description='"z" (Wald, the default) or "knha" (Hartung-Knapp-Sidik-Jonkman); random effects only.'
    )
    level: float = Field(DEFAULT_LEVEL, gt=0, lt=100, description="Confidence level, in percent.")


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pathway: PathwayRef
    analysis_type: AnalysisType = "standard"
    options: Options = Field(default_factory=lambda: Options(estimator=None, interval=None, level=DEFAULT_LEVEL))
    data: list[dict[str, Any]] = Field(
        description="One object per study, with the columns of the pathway's spec (GET /api/v1/meta-analysis/spec)."
    )
    labels: Labels | None = Field(None, description="Optional words for the interpretation sentence.")


class StudyRow(BaseModel):
    study: str
    yi: float | None
    vi: float | None
    weight: float | None
    used: bool


class RunResponse(BaseModel):
    pathway: PathwayRef
    analysis_type: AnalysisType
    options: Options
    summary: dict[str, float | None]
    ratio_scale: dict[str, float | None] | None = Field(
        None, description="For ratio metrics: the estimate and intervals back-transformed from the log scale."
    )
    studies: list[StudyRow]
    left_out: list[str] = Field(description="Studies the model did not use, such as double-zero studies for a ratio.")
    steps: list[dict[str, Any]] | None = Field(
        None, description="Cumulative or leave-one-out analysis: one row per study, on the model's scale."
    )
    r_code: str = Field(description="The R code that gives this result. Shown only; the service never runs it.")
    funnel: Funnel | None = Field(None, description="What the funnel plot needs, with its caption (#161).")
    interpretation: Interpretation | None = Field(
        None, description="One fixed sentence saying what the pooled result means, with its sources (#160)."
    )


@dataclass(frozen=True)
class Prepared:
    """A validated request, ready for the R service."""

    plan: dict[str, Any]
    columns: dict[str, list[Any]]
    options: Options


def _col(name: str) -> dict[str, str]:
    return {"column": name}


def check_pathway(pathway: PathwayRef) -> None:
    """The pathway must be one this builder knows. (Whether it is in the map and runnable is the endpoint's check.)"""
    shared = (pathway.framework, pathway.group) == (FRAMEWORK, GROUP)
    key = (pathway.datatype, pathway.outcome, pathway.model, pathway.method)
    if not shared or pathway.metric not in SUPPORTED.get(key, ()):
        raise ApiError(
            501,
            "pathway_not_implemented",
            "The plan builder has no plan for this pathway.",
            details=pathway_facts(pathway),
        )


def pathway_facts(pathway: PathwayRef) -> dict[str, Any]:
    return {"pathway": pathway.model_dump()}


def check_options(pathway: PathwayRef, analysis_type: str, options: Options, allowed_analyses: list[str]) -> None:
    errors: list[FieldError] = []
    if analysis_type not in allowed_analyses or analysis_type not in BUILDABLE:
        errors.append(
            FieldError(
                path="analysis_type",
                message=f"{pathway.method} supports {', '.join(a for a in allowed_analyses if a in BUILDABLE)}.",
            )
        )
    if pathway.model == COMMON or pathway.method != "IV":
        for name in ("estimator", "interval"):
            if getattr(options, name) is not None:
                message = "Only a random-effects inverse-variance analysis has a between-study variance to estimate."
                errors.append(FieldError(path=f"options.{name}", message=message))
    if errors:
        raise ApiError(422, "invalid_option", "An option does not apply to this pathway.", errors)


def data_spec(pathway: PathwayRef) -> DataSpec:
    """The study table a supported pathway reads (#158): counts for a binary outcome; means, SDs and sizes for a
    continuous one, whose means must be above 0 for a ratio of means (#198); each study's estimate and standard
    error, on the metric's scale, for precomputed estimates (#199)."""
    check_pathway(pathway)
    if pathway.datatype == PRECOMPUTED:
        return TWO_GROUP_PRECOMPUTED[pathway.metric]
    if pathway.outcome == BINARY:
        return TWO_GROUP_BINARY
    return TWO_GROUP_CONTINUOUS_POSITIVE if pathway.metric == "ROM" else TWO_GROUP_CONTINUOUS


def build_plan(pathway: PathwayRef, analysis_type: AnalysisType, options: Options) -> dict[str, Any]:
    """The R service plan for a supported pathway (README of r_service/ for the format)."""
    spec = data_spec(pathway)
    counts = {c.name: _col(c.name) for c in spec.columns if c.kind != "label"}
    study = _col("study")
    plan: dict[str, Any] = {}
    if pathway.method == "IV":
        # precomputed estimates go straight to the model, with their standard errors (decision 0023); arm-level data
        # are first turned into estimates and sampling variances by escalc
        uncertainty = {"sei": _col("sei")} if pathway.datatype == PRECOMPUTED else {"vi": _col("vi")}
        if pathway.datatype == ARM:
            effect_args: dict[str, Any]
            if pathway.outcome == CONTINUOUS:
                effect_args = {**CONTINUOUS_MEASURES[pathway.metric], **counts, "slab": study}
            else:
                effect_args = {"measure": pathway.metric, **counts, "slab": study}
            if pathway.metric in ("OR", "RR"):
                # studies with no events in either arm say nothing about a ratio (decision 0019)
                effect_args["drop00"] = True
            plan["effect"] = {"fn": "escalc", "args": effect_args}
        random = pathway.model == RANDOM
        plan["model"] = {
            "fn": "rma.uni",
            "args": {
                "yi": _col("yi"),
                **uncertainty,
                "slab": study,
                "method": (options.estimator or "REML") if random else "EE",
                "test": (options.interval or "z") if random else "z",
                "level": options.level,
            },
        }
    elif pathway.method == "MH":
        plan["model"] = {
            "fn": "rma.mh",
            "args": {"measure": pathway.metric, **counts, "slab": study, "level": options.level},
        }
    else:
        plan["model"] = {"fn": "rma.peto", "args": {**counts, "slab": study, "level": options.level}}
    if analysis_type in POST_STEPS:
        plan["post"] = {"fn": POST_STEPS[analysis_type]}
    plan["outputs"] = list(SUMMARY_KEYS)
    return plan


def prepare(request: RunRequest, allowed_analyses: list[str]) -> Prepared:
    """Check a request that names a runnable pathway, and build its plan. Nothing here reaches the network."""
    check_pathway(request.pathway)
    check_options(request.pathway, request.analysis_type, request.options, allowed_analyses)
    columns = check_data(request.data, data_spec(request.pathway))
    plan = build_plan(request.pathway, request.analysis_type, request.options)
    return Prepared(plan=plan, columns=columns, options=request.options)


def common_effect_plan(plan: dict[str, Any]) -> dict[str, Any] | None:
    """For a random-effects rma.uni plan, the same data fitted with a common effect: the funnel's centre (decision 0020).

    None when the plan is already common-effect (EE, rma.mh, rma.peto): its own estimate is the centre.
    """
    model = plan["model"]
    if model["fn"] != "rma.uni" or model["args"].get("method") == "EE":
        return None
    args = {**model["args"], "method": "EE", "test": "z"}
    return {
        **{k: v for k, v in plan.items() if k not in ("post", "outputs")},
        "model": {**model, "args": args},
        "outputs": ["estimate"],
    }


# ---- the R code shown ----------------------------------------------------------------------------------------------


def _r_value(value: Any) -> str:
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, str):
        # a JSON string literal is also a valid R string literal; study labels come from the user
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    raise TypeError(f"no R form for {value!r}")


def _r_args(args: dict[str, Any]) -> str:
    parts = []
    for name, value in args.items():
        shown = value["column"] if isinstance(value, dict) else _r_value(value)
        parts.append(f"{name} = {shown}")
    return ", ".join(parts)


def _r_data(columns: dict[str, list[Any]]) -> str:
    lines = [f"  {name} = c({', '.join(_r_value(v) for v in values)})" for name, values in columns.items()]
    return "dat <- data.frame(\n" + ",\n".join(lines) + ",\n  stringsAsFactors = FALSE\n)"


def render_r_code(plan: dict[str, Any], columns: dict[str, list[Any]], metric: str) -> str:
    """R code that gives the plan's result, written the way a metafor user would."""
    lines = ["library(metafor)", "", _r_data(columns), ""]
    effect = plan.get("effect")
    if effect:
        lines.append(f"dat <- {effect['fn']}({_r_args(effect['args'])}, data = dat)")
    model = plan["model"]
    # the columns the model reads are named in the arguments, so `data = dat` finds them
    lines.append(f"fit <- {model['fn']}({_r_args(model['args'])}, data = dat)")
    lines.append("print(fit)")
    if metric in RATIOS:
        lines += ["", "# back on the ratio scale", "pred <- predict(fit, transf = exp)", "print(pred)"]
    ce = common_effect_plan(plan)
    lines += ["", "# funnel plot: the 95% region is centred on the common-effect estimate (decision 0020)"]
    if ce is not None:
        lines.append(f"ce <- {ce['model']['fn']}({_r_args(ce['model']['args'])}, data = dat)")
        lines.append("funnel(ce, level = 95)")
    else:
        lines.append("funnel(fit, level = 95)")
    post = plan.get("post")
    if post:
        lines += ["", f"steps <- {post['fn']}(fit)", "print(steps)"]
    return "\n".join(lines) + "\n"


# ---- the answer ----------------------------------------------------------------------------------------------------


def _exp(value: float | None) -> float | None:
    if value is None:
        return None
    try:
        return math.exp(value)
    except OverflowError:
        return None


def build_response(
    request: RunRequest, prepared: Prepared, results: dict[str, Any], common_effect: float | None = None
) -> RunResponse:
    """`common_effect` is the estimate from `common_effect_plan`, for a random-effects plan; else the analysis's own."""
    summary: dict[str, float | None] = {key: results["summary"].get(key) for key in SUMMARY_KEYS}
    ratio_scale = None
    if request.pathway.metric in RATIOS:
        ratio_scale = {key: _exp(summary[key]) for key in BACK_TRANSFORMED}
    studies = [StudyRow.model_validate(row) for row in results["studies"]]
    read_on = ratio_scale if ratio_scale is not None else summary
    point, lower, upper = (read_on.get(key) for key in ("estimate", "ci_lower", "ci_upper"))
    interpretation = None
    if point is not None and lower is not None and upper is not None:
        interpretation = sentence(
            metric=request.pathway.metric,
            model=request.pathway.model,
            k=sum(s.used for s in studies),
            level=prepared.options.level,
            estimate=point,
            lower=lower,
            upper=upper,
            labels=request.labels,
        )
    # a random-effects plan is centred on its common-effect fit only; without that estimate there is no funnel,
    # rather than one centred on the wrong estimate (#173 audit)
    random_effects = common_effect_plan(prepared.plan) is not None
    centre = common_effect if random_effects else summary["estimate"]
    plot = None
    if centre is not None:
        plot = funnel(
            centre=centre,
            ratio=request.pathway.metric in RATIOS,
            odds=request.pathway.metric in ODDS,
            standardized=request.pathway.metric in STANDARDIZED,
            studies=[(s.study, s.yi, s.vi, s.used) for s in studies],
        )
    return RunResponse(
        pathway=request.pathway,
        analysis_type=request.analysis_type,
        options=prepared.options,
        summary=summary,
        ratio_scale=ratio_scale,
        studies=studies,
        left_out=[s.study for s in studies if not s.used],
        steps=results.get("steps"),
        r_code=render_r_code(prepared.plan, prepared.columns, request.pathway.metric),
        interpretation=interpretation,
        funnel=plot,
    )
