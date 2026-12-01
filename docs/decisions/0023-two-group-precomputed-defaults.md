# 0023: Data and defaults for the two-group precomputed pathways

Decided by the owner, 2026-11-30 (#199).

## Decision

The 30 interventional, two-group pathways whose studies each give an
estimate already computed (inverse variance, common and random effects,
with OR, RR, RD and AS for a binary outcome; MD, Hedges' g, Cohen's d,
SMDH, SMD1 and ROM for a continuous one; IRR, IRD and IRSD for counts over
person-time; HR for time to event; POR for an ordinal scale) run with these
choices. The between-study variance estimator and the random-effects
interval are decision 0019's: REML and the Wald interval by default, with
the same options.

- **Each study gives its estimate and its standard error.** The columns are
  `study`, `yi` and `sei`, and the plan is `rma.uni(yi, sei = sei)`. There
  is no `escalc` step, so nothing about the estimates is recomputed or
  corrected. Variances are not accepted as a second way in.
- **Ratios are entered on the natural log scale.** For OR, RR, ROM, IRR, HR
  and POR, `yi` is the log of the ratio and `sei` the standard error of that
  log. The column descriptions say so. As for the arm-level ratios, the
  result gives the log scale and the ratio back-transformed. Entering a ratio
  with its confidence interval, to be converted into a log and its standard
  error, is not offered.
- **One table per metric.** Every metric has the same three columns, but
  each table says what its `yi` holds (for RD a proportion, for IRD events
  per unit of person-time in one unit for every study) and carries its
  metric, so an example for one metric is never offered for another.
- **The metric decides only the reading.** The model is the same for every
  metric; the metric decides whether the result is back-transformed, which
  interpretation sentence is given, and the funnel plot's scale and caption.
- **POR has no published worked example yet** (owner, 2026-11-30). No open
  table of per-trial log proportional odds ratios with standard errors was
  found. POR is validated against metafor called directly, as SMDH and SMD1
  were in #198, and #209 looks for a published example. Its template row
  is the first BCG trial's log odds ratio: with two ordered categories, the
  proportional odds model is ordinary logistic regression.

## Sources

- **Cochrane Handbook 10.3.3** says that estimates and their standard
  errors can be pooled directly by the generic inverse-variance method, and
  that ratio measures are entered as natural logs, such as a log odds ratio
  with the standard error of the log odds ratio.
- **Handbook 6.3.1 and 6.3.2** show how a standard error is obtained from a
  confidence interval or P value, for differences and for ratios; for a
  ratio it is the standard error of the log. That conversion is left to the
  user for now.
- **Handbook 10.9** says log hazard ratios and their standard errors, for
  example from Cox models, are pooled by generic inverse variance; **6.8.1**
  reads the hazard ratio as how many times more or less likely a
  participant is to have the event at a given time, assumed constant over
  follow-up.
- **Handbook 10.8** says log rate ratios, and rate differences, can be
  pooled by inverse variance, and that a rate assumes the same risk of an
  event for every participant and over time; **6.7.1** defines both, notes
  that the time unit cancels in the rate ratio, and says units should be
  shown with results. A rate difference is in events per unit of
  person-time, so the column asks for one unit for every study.
- **Handbook 10.7** says log odds ratios and standard errors from a
  proportional odds model can be pooled by generic inverse variance;
  **6.6.1** states its assumption, one odds ratio for every cut-point of the
  ordered scale.
- **metafor's `rma.uni` reference** takes `sei` in place of `vi`. Read in
  metafor 5.0-1, the version `r_service/renv.lock` pins.

## Consequences

- A user with a ratio and its confidence interval must take its log and
  work out the standard error first (Handbook 6.3.2). A converter would be
  a new issue and needs its own validation.
- Pooling `escalc`'s estimates with their standard errors gives exactly the
  arm-level result, and a validation test checks this for every binary and
  continuous metric on dat.bcg and dat.normand1999. The arm-level pathways'
  decisions (0019 and 0022: `drop00`, the variance types, the bias
  corrections) apply to precomputed estimates only through how the user
  computed them.
- The funnel caption's caveat that an estimate and its standard error are
  related stays with what Handbook Table 13.3.b names: odds ratios (a
  precomputed OR included) and SMDs, not the proportional odds ratio (owner,
  PR #211 audit).
- The sentences for the new metrics (IRR, IRD, IRSD, HR, POR) state the
  assumption their source names: constant rates, proportional hazards,
  proportional odds.
- **Published examples** (owner, 2026-11-30, second PR of #199): Casebook
  takes data sets that come as estimates, dat.steurer2006 (HR, common
  effect, as its page pools them with the meta package under RevMan 5's
  settings), dat.bangertdrowns2004 (Hedges' g) and dat.michael2013 (MD),
  and dat.hart1999's log rate ratios and rate differences from `escalc`.
  Where a data set gives variances, the example holds `sqrt(vi)` to 10
  decimals, since at 6 a printed Q is missed by more than half a unit and the
  tolerance is not widened. dat.raudenbush1985 is not used (its page does not
  say whether its SMDs are g or d), nor dat.baskerville2012 (SMDs of change
  scores, from randomized and cohort studies together). The other metrics
  are checked against metafor only.
