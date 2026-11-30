# 0022: Defaults for the two-group continuous pathways

Decided by the owner, 2026-11-30 (#198).

## Decision

The 12 interventional, two-group, arm-level, continuous pathways (inverse
variance, common and random effects, with MD, Hedges' g, Cohen's d, SMDH,
SMD1 and ROM) run with these choices. The between-study variance estimator
and the random-effects interval are decision 0019's: REML and the Wald
interval by default, with the same options.

- **Sampling variances: metafor's defaults.** No `vtype` argument is given,
  so `escalc` uses `vtype = "LS"`. For MD that is the variance that doesn't
  assume equal variances in the two groups. For Hedges' g, Cohen's d and SMD1
  it is the usual large-sample variance. For SMDH it is Bonett's
  large-sample variance. The other choices (`"HO"` for MD; `"LS2"`, `"UB"`,
  `"AV"` and `"H0"` for the SMDs) are not offered.
- **Bias corrections: metafor's defaults.** Hedges' g, SMDH and SMD1 are
  corrected for small-sample bias. Cohen's d is the same measure with the
  correction turned off (`correct = FALSE`), as the map's call says. The
  ratio of means keeps metafor 5's bias correction of the log ratio
  (`correct = TRUE`), which the map's call `escalc(measure="ROM")` gives.
- **Ratio of means:** both means must be above 0. The check is in the column
  spec (`two_group_continuous_positive`), so the template, the upload check
  and `/run` agree. The estimate is a log ratio, and the result also gives it
  back-transformed, as for the binary ratios.
- **Group size:** each group needs at least 2 people, since a standard
  deviation needs two values.
- **Hedges' g is the SMD shown first.** Cohen's d, SMDH and SMD1 stay as
  alternatives.

The R code shown with a result then matches the map's exact calls, with no
extra arguments.

## Sources

- **Cochrane Handbook 6.5.1.1** describes the mean difference, in the
  outcome's own units, for studies that measure on the same scale.
- **Handbook 6.5.1.2** describes the standardized mean difference, in
  standard deviation units, and says that Cochrane's is the effect size
  known as Hedges' (adjusted) g. It also mentions Glass's delta, which uses
  the comparator group's SD alone. **Handbook 10.5.1** gives the choice
  between MD and SMD.
- **Handbook 6.5.1.3 and 10.5.1** say the ratio of means suits only outcomes
  that are above zero.
- **metafor's `escalc` reference**, "Outcome Measures for Two-Group
  Comparisons", sets out the default variances (`vtype = "LS"`) and their
  alternatives. It describes the small-sample corrections for SMD (Hedges
  1981), SMDH (Bonett 2009) and SMD1, and the correction of the log ratio of
  means (Lajeunesse 2015, eq. 8), each turned off with `correct = FALSE`.
  Read in metafor 5.0-1, the version `r_service/renv.lock` pins.

On dat.normand1999 the choice of variance barely moves the result: the
random-effects Hedges' g is −0.537 (95% CI −1.142 to 0.068) with `"LS"`
and −0.536 (−1.141 to 0.068) with `"UB"`. On dat.curtis1998 the corrected
and uncorrected common-effect log ratios of means are 0.20867 and 0.20883.

## Consequences

- A request can't change the variance type or the bias corrections.
  Offering them is a new decision.
- A validation test against a published value computed without a
  correction (Hedges, Gurevitch and Curtis 1999, for the ratio of means)
  states a tolerance that covers the correction, and its docstring says why.
  The Casebook examples (#207) don't need one: metadat's reference pages for
  dat.normand1999 and dat.curtis1998 are built with metafor 5, so their ROM
  values already carry the correction (Curtis's Q is 765.9358 corrected and
  769.0185 without, and the page prints the first). They are checked to the
  usual half unit in the last printed place.
- If metafor changes a default, the validation tests against values pinned
  in the example files fail, and the change becomes its own decision.
