"""One fixed sentence that says what a pooled result means (#160). No LLM: owner's decision on #150.

Each template states only what its source says about the measure and the model, cited by section below and in the
response. Sources (Cochrane Handbook, current version, read 2026-11-20; metafor's escalc() reference page):

- Risk ratio: the risk in one group as a multiple of the risk in the other (Handbook 6.4.1.2).
- Odds ratio: the same for odds, which are not risks; an OR is not an RR, and reading it as one is a common error
  (6.4.1.1, 6.4.1.3, 10.4.3).
- Peto odds ratio: an approximation to the OR that works well when events are rare, effects small and groups of
  similar size (10.4.2).
- Risk difference: a difference in risks (6.4.1.4); shown here in percentage points (the proportion times 100).
- Arcsine difference: asin(sqrt(p1)) - asin(sqrt(p2)); twice it is Cohen's h; positive means the event is more
  common in group 1 (metafor escalc(), measure "AS").
- Mean difference: how much the intervention changes the outcome on average, in the outcome's own units; for studies
  that all measure on the same scale (6.5.1.1).
- Standardized mean difference: the difference in means relative to the spread between participants, so in standard
  deviation units, for studies that measure on different scales; Cochrane's is Hedges' (adjusted) g, and Glass's
  delta uses the comparator group's SD alone (6.5.1.2). escalc(): measure "SMD" corrects Cohen's d for its positive
  small-sample bias, giving Hedges' g, unless correct=FALSE; "SMDH" divides by the square root of the average of the
  two variances, so the variances need not be equal; "SMD1" divides by the second group's SD, with the analogous
  correction. No rule of thumb for "small" or "large" is given (Handbook 15.5.3.1 presents them as debated, and is not
  yet a source in the map).
- Ratio of means: one group's mean as a multiple of the other's, for outcomes that can only be positive (6.5.1.3);
  escalc() measure "ROM" works on its log, with a small-sample bias correction (decision 0022).
- Rate ratio: one group's event rate (events over person-time) divided by the other's (6.7.1); its log is pooled
  by inverse variance, and a rate assumes the risk of an event is the same for every participant and over time
  (10.8).
- Rate difference: the difference between the two rates, also pooled by inverse variance (6.7.1, 10.8). The time
  unit cancels in the rate ratio, and units should be shown with results (6.7.1); a difference of rates is in events
  per unit of person-time, so it is read in the unit the studies used.
- Square-root rate difference: the difference between the square roots of the two rates (escalc(), measure
  "IRSD"); escalc() describes it only as a transformation, so the sentence says it is a transformed scale whose
  value is not a rate. It cites no Handbook section, which doesn't discuss it.
- Hazard ratio: how many times more or less likely a participant is to have the event at a given time in one group
  than in the other, assumed constant over follow-up (proportional hazards) (6.8.1); log hazard ratios and their
  standard errors are pooled by inverse variance (10.9).
- Proportional odds ratio: the odds ratio of a proportional odds model of an ordered scale, assumed the same at every
  cut-point of the scale (6.6.1); its log and standard error are pooled by inverse variance (10.7).
- Common effect: assumes every study estimates one shared effect (10.3.1). Random effects: assumes the studies'
  effects differ but are related (10.3.2), and its summary is their average (10.10.4.1).

The sentences never say "statistically significant" (Handbook 15.3.2, not yet a source in the map, so cited here
only) and make no causal claim. Labels a person
types are plain text: whitespace is collapsed and they are placed in the sentence as given, never interpreted.
"""

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

COMMON = "Common effect"
RANDOM = "Random effects"
MINUS = "−"

# What sets each standardized mean difference apart (Handbook 6.5.1.2; escalc(), "Outcome Measures for Two-Group
# Comparisons"). {control} is the control group's words.
SMD_WORDS: dict[str, str] = {
    "SMD_G": "This is Hedges' g: the pooled standard deviation of the two groups, with a correction for the bias"
    " that makes small studies overstate the size of the difference.",
    "SMD_D": "This is Cohen's d: the pooled standard deviation of the two groups, without a correction, so small"
    " studies tend to overstate the difference; Hedges' g corrects this.",
    "SMDH": "The standard deviation is the square root of the average of the two groups' variances, so the groups'"
    " variances need not be equal, with a correction for the bias that makes small studies overstate the size of"
    " the difference.",
    "SMD1": "The standard deviation is that of the {control} groups alone, as in Glass's delta, with a correction"
    " for the bias that makes small studies overstate the size of the difference.",
}
SMD_SECTIONS: dict[str, str] = {
    "SMD_G": 'measure "SMD"',
    "SMD_D": 'measure "SMD", correct=FALSE',
    "SMDH": 'measure "SMDH"',
    "SMD1": 'measure "SMD1"',
}


class Labels(BaseModel):
    """Optional words for the sentence, as a person would say them: "tuberculosis", "vaccinated", "unvaccinated"."""

    model_config = ConfigDict(extra="forbid")

    outcome: str | None = Field(
        None, max_length=60, pattern=r"^[^\r\n\t]*$", description="The event or measure, e.g. death, length of stay."
    )
    treatment: str | None = Field(None, max_length=40, pattern=r"^[^\r\n\t]*$", description="Group 1, e.g. vaccinated.")
    control: str | None = Field(None, max_length=40, pattern=r"^[^\r\n\t]*$", description="Group 2, e.g. placebo.")


class SourceRef(BaseModel):
    key: str = Field(description="A source key of the map (map.json `sources`).")
    section: str


class Interpretation(BaseModel):
    text: str
    sources: list[SourceRef]


Model = Literal["Common effect", "Random effects"]


def _clean(text: str | None, default: str) -> str:
    words = " ".join((text or "").split())
    return words or default


def _num(value: float, places: int) -> str:
    """A number as shown in the sentence, with a true minus sign."""
    text = f"{value:.{places}f}"
    return text.replace("-", MINUS) if not set(text) <= {"-", "0", "."} else text.lstrip("-")


def _interval(level: float, lower: float, upper: float, places: int, unit: str = "") -> str:
    shown = f"{level:g}"
    return f"{shown}% CI {_num(lower, places)}{unit} to {_num(upper, places)}{unit}"


def _places(*values: float) -> int:
    """Decimals for a mean difference, whose units are the outcome's: enough for 3 significant digits, at least 2."""
    largest = max(abs(v) for v in values)
    if largest == 0 or not math.isfinite(largest):
        return 2
    return min(6, max(2, 2 - math.floor(math.log10(largest))))


def _opening(model: str, k: int) -> tuple[str, list[SourceRef]]:
    studies = f"{k} studies"
    if k == 1:
        # double-zero studies dropped from a ratio can leave one; nothing is shared or averaged then
        return "From the 1 study used,", [SourceRef(key="CH-10", section="10.3.1" if model == COMMON else "10.3.2")]
    if model == RANDOM:
        # different but related effects (10.3.2), whose average the summary is (10.10.4.1; #172 audit)
        averaged = [SourceRef(key="CH-10", section="10.3.2"), SourceRef(key="CH-10", section="10.10.4.1")]
        return f"On average across the {studies},", averaged
    return f"Assuming one effect shared by all {studies},", [SourceRef(key="CH-10", section="10.3.1")]


def sentence(
    *,
    metric: str,
    model: str,
    k: int,
    level: float,
    estimate: float,
    lower: float,
    upper: float,
    labels: Labels | None = None,
) -> Interpretation:
    """The sentence for a pooled result. `estimate`, `lower` and `upper` are on the scale the metric is read on:
    the ratio itself for OR, RR, PETO, ROM, IRR, HR and POR (not its log), the difference for the others."""
    words = labels or Labels(outcome=None, treatment=None, control=None)
    outcome = _clean(words.outcome, "")
    of = f" of {outcome}" if outcome else ""
    treatment = _clean(words.treatment, "treatment")
    control = _clean(words.control, "control")
    opening, model_source = _opening(model, k)
    tail = ""
    if model == RANDOM and k > 1:
        tail = " This is the average of effects that may differ between studies, not one shared effect."

    if metric == "RR":
        body = (
            f" the risk{of} in the {treatment} groups was {_num(estimate, 2)} times the risk in the {control} groups"
            f" ({_interval(level, lower, upper, 2)})."
        )
        sources = [SourceRef(key="CH-6", section="6.4.1.2")]
    elif metric in ("OR", "PETO"):
        body = (
            f" the odds{of} in the {treatment} groups were {_num(estimate, 2)} times the odds in the {control} groups"
            f" ({_interval(level, lower, upper, 2)})."
            " Odds are not risks, so this is not a risk ratio; the two differ most when the event is common."
        )
        sources = [
            SourceRef(key="CH-6", section="6.4.1.1"),
            SourceRef(key="CH-6", section="6.4.1.3"),
            SourceRef(key="CH-10", section="10.4.3"),
        ]
        if metric == "PETO":
            body += (
                " Peto's method gives an approximation to the odds ratio that works well when events are rare,"
                " effects are small and the groups are of similar size."
            )
            sources.append(SourceRef(key="CH-10", section="10.4.2"))
    elif metric == "RD":
        points = estimate * 100
        if round(points, 1) == 0:
            change = "differed by less than 0.05 percentage points from the risk"
        else:
            change = f"was {_num(abs(points), 1)} percentage points {'higher' if points > 0 else 'lower'} than the risk"
        body = (
            f" the risk{of} in the {treatment} groups {change} in the {control} groups"
            f" ({_interval(level, lower * 100, upper * 100, 1)} percentage points)."
        )
        sources = [SourceRef(key="CH-6", section="6.4.1.4")]
    elif metric == "AS":
        body = (
            f" the arcsine difference{of} between the {treatment} and {control} groups was {_num(estimate, 3)}"
            f" ({_interval(level, lower, upper, 3)})."
            f" It is the difference in arcsine square root transformed risks: positive means the event was more common"
            f" in the {treatment} groups, and twice it is Cohen's h. It has no direct reading as a risk."
        )
        sources = [SourceRef(key="MF-escalc", section='measure "AS"')]
    elif metric == "MD":
        places = _places(estimate, lower, upper)
        body = (
            f" the mean difference{of} between the {treatment} and {control} groups was {_num(estimate, places)}"
            f" ({_interval(level, lower, upper, places)}), in the outcome's own units."
            f" Positive means a higher mean in the {treatment} groups."
        )
        sources = [SourceRef(key="CH-6", section="6.5.1.1")]
    elif metric in SMD_WORDS:
        body = (
            f" the standardized mean difference{of} between the {treatment} and {control} groups was"
            f" {_num(estimate, 2)} ({_interval(level, lower, upper, 2)})."
            f" It is the difference in means divided by a standard deviation, so it is in standard deviations, not in"
            f" the outcome's own units. Positive means a higher mean in the {treatment} groups. "
            + SMD_WORDS[metric].format(control=control)
        )
        sources = [SourceRef(key="CH-6", section="6.5.1.2"), SourceRef(key="MF-escalc", section=SMD_SECTIONS[metric])]
    elif metric == "ROM":
        body = (
            f" the mean{of} in the {treatment} groups was {_num(estimate, 2)} times the mean in the {control} groups"
            f" ({_interval(level, lower, upper, 2)})."
            " A ratio of means suits outcomes that can only be positive."
        )
        sources = [SourceRef(key="CH-6", section="6.5.1.3"), SourceRef(key="MF-escalc", section='measure "ROM"')]
    elif metric == "IRR":
        body = (
            f" the rate{of} in the {treatment} groups was {_num(estimate, 2)} times the rate in the {control} groups"
            f" ({_interval(level, lower, upper, 2)})."
            " A rate is events per unit of person-time, and assumes the risk of an event is the same for every"
            " participant and over time."
        )
        sources = [SourceRef(key="CH-6", section="6.7.1"), SourceRef(key="CH-10", section="10.8")]
    elif metric == "IRD":
        places = _places(estimate, lower, upper)
        body = (
            f" the difference in the rate{of} between the {treatment} and {control} groups was"
            f" {_num(estimate, places)} ({_interval(level, lower, upper, places)}) events per unit of person-time,"
            " in the unit the studies' estimates were entered in."
            f" Positive means a higher rate in the {treatment} groups. A rate assumes the risk of an event is the"
            " same for every participant and over time."
        )
        sources = [SourceRef(key="CH-6", section="6.7.1"), SourceRef(key="CH-10", section="10.8")]
    elif metric == "IRSD":
        body = (
            f" the square-root rate difference{of} between the {treatment} and {control} groups was"
            f" {_num(estimate, 3)} ({_interval(level, lower, upper, 3)})."
            " It is the difference between the square roots of the two groups' rates, a transformed scale:"
            f" positive means a higher rate in the {treatment} groups, but the value itself is not a rate."
        )
        sources = [SourceRef(key="MF-escalc", section='measure "IRSD"')]
    elif metric == "HR":
        body = (
            f" the hazard{of} in the {treatment} groups was {_num(estimate, 2)} times the hazard in the {control}"
            f" groups ({_interval(level, lower, upper, 2)}): at any given time, how many times as likely a"
            f" participant in the {treatment} groups was to have the event as one in the {control} groups."
            " This assumes the ratio stays the same throughout follow-up (proportional hazards)."
        )
        sources = [SourceRef(key="CH-6", section="6.8.1"), SourceRef(key="CH-10", section="10.9")]
    elif metric == "POR":
        body = (
            f" the proportional odds ratio{of} between the {treatment} and {control} groups was {_num(estimate, 2)}"
            f" ({_interval(level, lower, upper, 2)})."
            f" It is the odds of being above rather than below a cut-point of the ordered scale in the {treatment}"
            f" groups, as a multiple of those odds in the {control} groups, assumed the same wherever the scale is"
            " cut (proportional odds). Which end of the scale counts as above follows how the studies set up their"
            " models."
        )
        sources = [SourceRef(key="CH-6", section="6.6.1"), SourceRef(key="CH-10", section="10.7")]
    else:
        raise ValueError(f"no sentence for metric {metric!r}")
    return Interpretation(text=opening + body + tail, sources=[*sources, *model_source])
