"""What a study table must hold for a pathway (#158): one spec, read by every place that needs it.

`/run`'s check, the upload check, the Workbench's "What the file needs" table and the CSV template all come from the
spec here, so none of them can disagree with what the server accepts. Column names are metafor's own argument
names, so the R code shown with a result reads the same table.
"""

import csv
import io
import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .errors import ApiError, FieldError


class SpecColumn(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str = Field(description="The column's name in the file: metafor's argument name.")
    label: str = Field(description="A short plain name for the column.")
    description: str = Field(description="What the column holds, in plain words.")
    example: str = Field(
        description="A real value from the first study of a published dataset: the table's Casebook example where it"
        " has one."
    )
    kind: Literal["label", "count", "mean", "sd", "estimate", "se"] = Field(
        description="label: text; count: a whole number; mean: any number; sd: a number above 0; estimate: any"
        " number; se: a standard error, above 0."
    )


class EventsTotal(BaseModel):
    model_config = ConfigDict(frozen=True)

    events: str
    total: str


class DataSpec(BaseModel):
    model_config = ConfigDict(frozen=True)

    columns: tuple[SpecColumn, ...]
    events_totals: tuple[EventsTotal, ...] = Field(description="Pairs where the events can't exceed the total.")
    min_count: int = Field(0, description="The smallest value a count column may hold.")
    positive: tuple[str, ...] = Field((), description="Mean columns that must be above 0 (a ratio of means).")
    metric: str | None = Field(
        None,
        description="For a table of precomputed estimates, the metric they are on: such a table fits only that"
        " metric's pathways, though every metric's table has the same columns (#199).",
    )
    min_studies: int
    max_studies: int
    rules: tuple[str, ...] = Field(description="The checks, in plain words.")


def _rules(spec: "DataSpec") -> tuple[str, ...]:
    def named(kind: str, leave_out: tuple[str, ...] = ()) -> str:
        return ", ".join(f"`{c.name}`" for c in spec.columns if c.kind == kind and c.name not in leave_out)

    def are(names: str, what: str) -> str:
        # one column "is a number", several "are numbers"
        return f"{names} is a {what}." if "," not in names else f"{names} are {what.replace('number', 'numbers')}."

    labels = [c.name for c in spec.columns if c.kind == "label"]
    counts = named("count")
    means = named("mean", spec.positive)
    sds = named("sd")
    estimates = named("estimate")
    ses = named("se")
    least = f", at least {spec.min_count}" if spec.min_count > 0 else ", not negative"
    return (
        f"At least {spec.min_studies} and at most {spec.max_studies} studies, one per row.",
        *(f"`{name}` is a label, different on every row." for name in labels),
        *([f"{counts} are whole numbers{least}."] if counts else []),
        *(f"`{p.events}` is between 0 and `{p.total}`." for p in spec.events_totals),
        *(f"`{p.total}` is at least 1." for p in spec.events_totals),
        *([f"{means} are numbers, written with a dot for decimals."] if means else []),
        *([f"{', '.join(f'`{c}`' for c in spec.positive)} are numbers above 0."] if spec.positive else []),
        *([f"{sds} are numbers above 0."] if sds else []),
        *([are(estimates, "number, written with a dot for decimals")] if estimates else []),
        *([are(ses, "number above 0")] if ses else []),
        "Other columns are ignored.",
    )


def _spec(
    columns: tuple[SpecColumn, ...],
    pairs: tuple[EventsTotal, ...] = (),
    *,
    min_count: int = 0,
    positive: tuple[str, ...] = (),
    least: int = 2,
    most: int = 2000,
    metric: str | None = None,
) -> DataSpec:
    draft = DataSpec(
        columns=columns,
        events_totals=pairs,
        min_count=min_count,
        positive=positive,
        metric=metric,
        min_studies=least,
        max_studies=most,
        rules=(),
    )
    return draft.model_copy(update={"rules": _rules(draft)})


# Two groups, a yes-or-no outcome, counts for each group: the 12 runnable pathways (#148). The example row is the
# first BCG vaccine trial (Aronson 1948): 4 of 123 vaccinated and 11 of 139 unvaccinated got tuberculosis.
TWO_GROUP_BINARY = _spec(
    (
        SpecColumn(
            name="study",
            label="Study",
            description="A short name for the study, different for each row",
            example="Aronson 1948",
            kind="label",
        ),
        SpecColumn(
            name="ai",
            label="Events, treatment",
            description="People with the event in the treatment group",
            example="4",
            kind="count",
        ),
        SpecColumn(
            name="n1i",
            label="People, treatment",
            description="People in the treatment group",
            example="123",
            kind="count",
        ),
        SpecColumn(
            name="ci",
            label="Events, control",
            description="People with the event in the control group",
            example="11",
            kind="count",
        ),
        SpecColumn(
            name="n2i",
            label="People, control",
            description="People in the control group",
            example="139",
            kind="count",
        ),
    ),
    (EventsTotal(events="ai", total="n1i"), EventsTotal(events="ci", total="n2i")),
)


def _arm(group: str, n: str, m: str, sd: str, values: tuple[str, str, str]) -> tuple[SpecColumn, ...]:
    people, mean, spread = values
    return (
        SpecColumn(
            name=m,
            label=f"Mean, {group}",
            description=f"The outcome's mean in the {group} group",
            example=mean,
            kind="mean",
        ),
        SpecColumn(
            name=sd,
            label=f"SD, {group}",
            description=f"The outcome's standard deviation in the {group} group",
            example=spread,
            kind="sd",
        ),
        SpecColumn(
            name=n, label=f"People, {group}", description=f"People in the {group} group", example=people, kind="count"
        ),
    )


# Two groups, a measured outcome, the mean, SD and size of each group (#198). The example row is the first study of
# metadat's dat.normand1999 (Edinburgh): length of hospital stay in days, 55 (SD 47) for 155 people in specialist
# care and 75 (SD 64) for 156 in routine care. A sample SD needs at least 2 people in a group.
_CONTINUOUS_COLUMNS = (
    SpecColumn(
        name="study",
        label="Study",
        description="A short name for the study, different for each row",
        example="Edinburgh",
        kind="label",
    ),
    *_arm("treatment", "n1i", "m1i", "sd1i", ("155", "55", "47")),
    *_arm("control", "n2i", "m2i", "sd2i", ("156", "75", "64")),
)
TWO_GROUP_CONTINUOUS = _spec(_CONTINUOUS_COLUMNS, min_count=2)
# The ratio of means needs outcomes that can only be positive (Cochrane Handbook 6.5.1.3), and metafor takes its log
TWO_GROUP_CONTINUOUS_POSITIVE = _spec(_CONTINUOUS_COLUMNS, min_count=2, positive=("m1i", "m2i"))


# Two groups, each study's estimate and its standard error already computed (#199; decision 0023): the generic
# inverse-variance method's data (Cochrane Handbook 10.3.3). A ratio is entered as its natural log, with the standard
# error of that log (10.3.3, 6.3.2). Every metric has the same three columns; what `yi` holds is the metric's.
#
# The example rows are the first study of a published dataset, to 4 decimals: the binary metrics are escalc() on the
# first BCG trial (Aronson 1948, metafor's dat.bcg); the continuous ones escalc() on dat.normand1999's first study
# (Edinburgh); the rates escalc() on metadat's dat.hart1999 (AFASAK, person-time in years); the hazard ratio is
# printed in metadat's dat.steurer2006 (FCG on CLL 1996). No open table of proportional odds ratios was found (#209),
# so POR's row is the first BCG trial's log odds ratio: with two ordered categories the proportional odds model is
# ordinary logistic regression, so that value is a proportional odds ratio on a two-category scale (owner, #199).
_ESTIMATES: dict[str, tuple[str, str, str, str, str]] = {
    # metric: (label, what yi holds, study, yi, sei)
    "OR": ("Log odds ratio", "log:odds ratio", "Aronson 1948", "-0.9387", "0.5976"),
    "RR": ("Log risk ratio", "log:risk ratio", "Aronson 1948", "-0.8893", "0.5706"),
    "RD": (
        "Risk difference",
        "The study's risk difference, treatment minus control, as a proportion (0.05 is 5 percentage points)",
        "Aronson 1948",
        "-0.0466",
        "0.0279",
    ),
    "AS": (
        "Arcsine difference",
        "The study's arcsine square-root risk difference, treatment minus control",
        "Aronson 1948",
        "-0.1038",
        "0.0619",
    ),
    "MD": (
        "Mean difference",
        "The study's mean difference, treatment minus control, in the outcome's own units",
        "Edinburgh",
        "-20",
        "6.3646",
    ),
    "SMD_G": (
        "Hedges' g",
        "The study's standardized mean difference as Hedges' g (with the small-sample correction), treatment minus"
        " control",
        "Edinburgh",
        "-0.3552",
        "0.1143",
    ),
    "SMD_D": (
        "Cohen's d",
        "The study's standardized mean difference as Cohen's d (without the small-sample correction), treatment"
        " minus control",
        "Edinburgh",
        "-0.3560",
        "0.1143",
    ),
    "SMDH": (
        "SMD, unequal variances",
        "The study's standardized mean difference divided by the square root of the average of the two groups'"
        " variances, treatment minus control",
        "Edinburgh",
        "-0.3553",
        "0.1147",
    ),
    "SMD1": (
        "SMD, control group's SD",
        "The study's standardized mean difference divided by the control group's standard deviation alone,"
        " treatment minus control",
        "Edinburgh",
        "-0.3110",
        "0.1148",
    ),
    "ROM": ("Log ratio of means", "log:ratio of means", "Edinburgh", "-0.3101", "0.0968"),
    "IRR": ("Log rate ratio", "log:incidence rate ratio", "AFASAK", "-0.7842", "0.4047"),
    "IRD": (
        "Rate difference",
        "The study's incidence rate difference, treatment minus control, in events per unit of person-time; the"
        " same unit (such as person-years) for every study",
        "AFASAK",
        "-0.0259",
        "0.0131",
    ),
    "IRSD": (
        "Square-root rate difference",
        "The difference between the square roots of the two groups' incidence rates, treatment minus control; the"
        " same person-time unit for every study",
        "AFASAK",
        "-0.0709",
        "0.0351",
    ),
    "HR": ("Log hazard ratio", "log:hazard ratio", "FCG on CLL 1996", "-0.5920", "0.3450"),
    "POR": ("Log proportional odds ratio", "log:proportional odds ratio", "Aronson 1948", "-0.9387", "0.5976"),
}


def _precomputed(metric: str) -> DataSpec:
    label, what, study, yi, sei = _ESTIMATES[metric]
    if what.startswith("log:"):
        ratio = what.removeprefix("log:")
        described = f"The natural log of the study's {ratio}, treatment versus control (not the ratio itself)"
        of = f"The standard error of the log {ratio} (not of the ratio)"
    else:
        described = what
        of = "The standard error of the study's estimate, on the same scale"
    columns = (
        SpecColumn(
            name="study",
            label="Study",
            description="A short name for the study, different for each row",
            example=study,
            kind="label",
        ),
        SpecColumn(name="yi", label=label, description=described, example=yi, kind="estimate"),
        SpecColumn(name="sei", label="Standard error", description=of, example=sei, kind="se"),
    )
    return _spec(columns, metric=metric)


TWO_GROUP_PRECOMPUTED: dict[str, DataSpec] = {metric: _precomputed(metric) for metric in _ESTIMATES}


# Each table by the name an example file uses for it (#162)
SPECS: dict[str, DataSpec] = {
    "two_group_binary": TWO_GROUP_BINARY,
    "two_group_continuous": TWO_GROUP_CONTINUOUS,
    "two_group_continuous_positive": TWO_GROUP_CONTINUOUS_POSITIVE,
    **{f"two_group_precomputed_{metric.lower()}": spec for metric, spec in TWO_GROUP_PRECOMPUTED.items()},
}


def check_data(rows: list[dict[str, Any]], spec: DataSpec) -> dict[str, list[Any]]:
    """The study table as columns, or a 422 `invalid_data` with a path for every problem found.

    Problems in each row's own fields come first, row by row; then the checks across columns (events above the total,
    a total of 0).
    """
    errors: list[FieldError] = []
    if len(rows) < spec.min_studies:
        message = f"At least {spec.min_studies} studies are needed; got {len(rows)}."
        errors.append(FieldError(path="data", message=message))
    if len(rows) > spec.max_studies:
        message = f"At most {spec.max_studies} studies are accepted; got {len(rows)}."
        errors.append(FieldError(path="data", message=message))
    kept = rows[: spec.max_studies]
    columns: dict[str, list[Any]] = {c.name: [] for c in spec.columns}
    labels: dict[str, int] = {}
    for i, row in enumerate(kept):
        for column in spec.columns:
            name, path = column.name, f"data.{i}.{column.name}"
            if name not in row or row[name] is None or row[name] == "":
                errors.append(FieldError(path=path, message="Required."))
                columns[name].append(None)
            elif column.kind == "label":
                columns[name].append(_label(row[name], path, i, labels, errors))
            elif column.kind == "count":
                columns[name].append(_whole_number(row[name], path, errors, spec.min_count))
            else:
                above_zero = column.kind in ("sd", "se") or name in spec.positive
                columns[name].append(_number(row[name], path, errors, above_zero))
    for i in range(len(kept)):
        for pair in spec.events_totals:
            e, n = columns[pair.events][i], columns[pair.total][i]
            if e is not None and n is not None and not 0 <= e <= n:
                message = f"Must be between 0 and {pair.total} ({n})."
                errors.append(FieldError(path=f"data.{i}.{pair.events}", message=message))
            if n is not None and n < 1:
                errors.append(FieldError(path=f"data.{i}.{pair.total}", message="Must be at least 1."))
    if errors:
        raise ApiError(422, "invalid_data", "The study table is not valid for this pathway.", errors)
    return columns


def _label(value: Any, path: str, i: int, labels: dict[str, int], errors: list[FieldError]) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        errors.append(FieldError(path=path, message="Must be a text label."))
        return None
    label = str(value).strip()
    if label in labels:
        errors.append(FieldError(path=path, message=f"Duplicates the label of data.{labels[label]}."))
    labels.setdefault(label, i)
    return label


def _whole_number(value: Any, path: str, errors: list[FieldError], least: int = 0) -> int | None:
    """A count: a whole number, not a boolean, not negative (or not below `least`). JSON 5.0 is accepted as 5."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        errors.append(FieldError(path=path, message="Must be a whole number."))
        return None
    if isinstance(value, float) and not (math.isfinite(value) and value.is_integer()):
        errors.append(FieldError(path=path, message="Must be a whole number."))
        return None
    if value < 0:
        errors.append(FieldError(path=path, message="Must not be negative."))
        return None
    if value < least:
        errors.append(FieldError(path=path, message=f"Must be at least {least}."))
        return None
    return int(value)


def _number(value: Any, path: str, errors: list[FieldError], above_zero: bool) -> float | None:
    """A mean, an SD, an estimate or a standard error: a finite number, not a boolean; above 0 for an SD, a standard
    error or the mean of a ratio of means."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        errors.append(FieldError(path=path, message="Must be a number."))
        return None
    if above_zero and value <= 0:
        errors.append(FieldError(path=path, message="Must be above 0."))
        return None
    return value


def template_csv(spec: DataSpec) -> str:
    """A CSV with the spec's header and its one example row."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow([c.name for c in spec.columns])
    writer.writerow([c.example for c in spec.columns])
    return out.getvalue()
