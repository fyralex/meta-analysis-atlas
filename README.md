# Meta-Analysis Atlas

A map of meta-analysis: every valid route from a research question to a
pooled result, in the order a methodologist asks the questions.

```
Framework → Group structure → Datatype → Outcome type → Model → Method → Metric
```

The map covers five frameworks (interventional, including network
meta-analysis; diagnostic test accuracy; prognosis; association; measurement
reliability) and 540 pathways. Every entry cites its source: the Cochrane
Handbook, the documentation of the R package that runs it, or a methods paper
or textbook. Entries that haven't been confirmed against a primary source
are marked as such.

## Status

Version 0.1 is the map and three apps for exploring it. The Workbench, being
built in v0.2, runs the 54 pathways marked runnable below on a CSV or a
published example, with the backend and its R service
(`POST /api/v1/meta-analysis/run`, see [`backend/README.md`](backend/README.md)).
**The published site doesn't run analyses yet:** it has no server, so the
Workbench runs only on your own computer (see below). Each pathway has a status:

| Status | Pathways | Meaning |
|---|---|---|
| Planned | 390 | Confirmed from its sources; its engine is on the roadmap |
| Specified | 86 | Confirmed from its sources; not planned yet |
| To check | 10 | Not yet confirmed from a primary source |
| Runnable | 54 | Passes a validation test against a published worked example or the R package itself. The interventional, two-group pathways: from arm-level data, a binary outcome with inverse variance, Mantel-Haenszel and Peto, and a continuous outcome with inverse variance (mean difference, four standardised mean differences and the ratio of means); and from each study's precomputed estimate and standard error, all 15 metrics for binary, continuous, count, ordinal and time-to-event outcomes with inverse variance |

A pathway becomes runnable only when it passes a validation test, against a
published worked example or the R package run on the same data
([how statuses are set](docs/decisions/0001-pathway-status.md)).

## The apps

**Pathfinder** asks up to six questions, one at a time, in a methodologist's
order: the kind of question, what each study compares, what it reported, and
the outcome. Each option is named in plain words, with an example and its
source; a switch shows the technical names. Options the map rules out say
why. For binary outcomes from arm-level counts, compared between two groups or
across a network, it asks whether events are rare, and when both models fit
it asks whether true effects are expected to differ. Neither answer removes a
pathway ([why](docs/decisions/0005-pathfinder-advisory-questions.md)). The
side panel shows the answers so far as a path on a small, read-only 3D map.

![Pathfinder after two answers, asking what each study reported](docs/screenshots/pathfinder.png)

The results come answer first: how many analyses fit, then the advice the
answers asked for, then the analyses grouped by method. Each method opens to
what its card says, its effect measures, its status and its sources.

![Pathfinder's results for a two-group binary outcome](docs/screenshots/results.png)

**Cards** gives every choice, rule and glossary term a card. A choice's card
says what it is, then when to use it and its cautions, each line with its
source, then the R call, the rules behind its limits (each in plain words) and
the terms it uses, which open on the card. A choice's card has no teaching
text where no source that covers it has been read yet. A glossary of 14 terms is
linked from the cards that use them.

![The card for Peto's method](docs/screenshots/cards.png)

**Atlas** shows every pathway as a 3D map: one layer per tier, with lines
joining the nodes that go together. Drag to turn it, scroll to zoom; the
arrow keys and + and - work too. Clicking a node keeps only the pathways
through it, and again undoes it. A grey node says why it doesn't fit, citing
the rule or source behind it where there is one. Beside the map, a read-only
panel shows what was clicked and the options at the next step. A text view
lists the same nodes and counts for screen readers and the keyboard, and is
used where 3D can't be drawn.

![The Atlas: the 3D map with two choices made, and the panel beside it](docs/screenshots/atlas-3d.png)

**Workbench** (v0.2, in progress) runs a runnable pathway on your studies.
Pathfinder's results and the Atlas link each runnable analysis to it. It shows
what the CSV file needs (from the backend's column spec) with a template to
download, the settings with their sources, and loads either your file or a
published example. The backend checks the studies, and each problem names its
row, study and column, with the cell marked in the table as read. Once the
studies pass, Run gives the pooled estimate with its confidence interval and a
fixed sentence saying what it means (with the event and group names you type,
if any), the prediction interval, I², τ² or Cochran's Q, a forest plot and a
funnel plot drawn in the browser with D3, any studies left out and why, and
the R code that gives the same numbers, with a copy button.

**Casebook**, under the Workbench, lists the published example datasets: each
one's description, source, where its published values are printed, and the
runnable analyses it fits. Choose one of those analyses and "Open in
Workbench" loads the example into it, ready to run, at the confidence level of
its published values when they state one (90% for Rothman's), and with their
between-study variance estimator when it isn't REML; both can still be
changed in the settings. The data sit behind a
fold, with a CSV download. There are ten examples. For a binary outcome:
the BCG vaccine trials (Colditz et al. 1994), the beta-blocker trials of Yusuf
et al. (1985, Table 6; Peto's method) and the tolbutamide trial by age group
from Rothman et al. (2008, Table 15-1; Mantel-Haenszel, at the book's 90%
level). For a continuous outcome: the stroke-unit trials of Normand (1999) and
the elevated-CO2 plant data of Hedges, Gurevitch and Curtis (1999; ratio of
means, DerSimonian-Laird). With each study's estimate already computed: the
log hazard ratios of Steurer et al. (2006; common effect, as RevMan 5 pools
them), the Hedges' g values of Bangert-Drowns et al. (2004), the mean
differences of Michael et al. (2013), and the log rate ratios and rate
differences of Hart et al. (1999), as two examples since a table of estimates
holds one metric. Each of these runs with its own metric's two analyses. The Workbench
and Casebook need the backend and the R service:
without them they say so and link here.

**Proof**, also under the Workbench, shows how each runnable analysis is
checked: whether all of them pass, the date of the validation run and its R
and metafor versions, and one row per analysis with our estimate, the
published one where metafor's documentation prints it, and the result of each
of the three kinds of check (published values, metafor called directly, and
the R code the Workbench shows). Below the table it lists the published-value
checks on the other examples (Peto on Yusuf's table 6, Mantel-Haenszel risk
difference and risk ratio on Rothman's Table 15-1, the random-effects ratio
of means on Hedges, Gurevitch and Curtis's data, and the five precomputed
examples above), each with its data set and confidence level. It reads the results file the validation run
writes (`proof.json`); each release carries its own, and the page says so
when there is none.

**How the map changed**, a tab under the Atlas, is the map's history: today's
pathway counts by status beside the first release's, then every release,
newest first (and the changes merged since the last one), with its net change
in pathways. Under each, one row per pull request that changed the map: its
title, links to the PR and its issues, and what it did to the pathways
(removed, added, renamed, status moved, "new" badge on or off), with the
pathways themselves behind a fold. Changes to wording and cards alone are
folded into one line per release. It is worked out from git history by
`scripts/map_history.py`, which writes `map-history.json`; the Pages build
runs it, and the page says so when the file isn't there.

## How the map is built

The map is the specification. All of its data is in one file,
[`spec/build_map.py`](spec/build_map.py), and everything else is generated
from it. Pathways aren't listed by hand: the generator combines the branches,
methods and metrics and keeps the combinations the rules allow.

```mermaid
flowchart LR
  B["spec/build_map.py<br/>sources, branches, methods,<br/>metrics, rules, teaching text"]
  B --> M["map.json<br/>every pathway"]
  B --> W["why_not.json<br/>why two choices never meet"]
  B --> C["cards.json<br/>a card per choice, rule and term"]
  B --> D["backbone.md, tree.md, map.html<br/>for reading"]
  B -- "--lock" --> L["pathways.lock.json<br/>the pathways, pinned"]
  M --> A["Atlas, Pathfinder, Cards"]
  W --> A
  C --> A
  L -. "tests compare" .-> M
```

To read the map without the apps:

- [`spec/tree.md`](spec/tree.md): the full tree as text.
- [`spec/backbone.md`](spec/backbone.md): the metrics, methods and rules,
  each with its source.
- `spec/map.html`: a searchable page; download it and open it in a browser.

## Run the apps locally

With Node 22 or later:

```bash
npm ci --prefix frontend
npm --prefix frontend run dev    # then open http://localhost:5173
```

The apps read the map from `spec/` when they are built.

The Workbench also needs the backend and its R service. The simplest way is
Docker Compose, which serves the apps, the backend and the R service together
at http://localhost:8080:

```bash
docker compose up --build
```

To use the dev server instead, start the R service and the backend (see
[`backend/README.md`](backend/README.md)) and point the apps at the backend
with `VITE_API_BASE=http://localhost:8080`, with `ATLAS_CORS_ORIGINS` allowing
http://localhost:5173.

## Add or change a pathway

1. Open an issue that says what should change and why, with a source: a
   Cochrane Handbook section, the documentation of the R function, or a
   methods paper.
2. On a branch named `feat/<issue>-<slug>`, edit the data in
   `spec/build_map.py`: a branch, a method (with its R function, the models
   it fits and the data it reads), a metric (with its exact call, such as
   `escalc(measure="SMD")`) or a rule. Give every entry its source. Mark an
   entry not yet confirmed from a primary source `verified=False`, and one
   that isn't in the reviewed draft the map started from `added=True`.
3. Run `python3 spec/build_map.py --lock`. The diff of
   `spec/pathways.lock.json` lists every pathway added or removed. Then run
   `scripts/check.sh`; every check must pass.
4. Open a pull request for the map change alone that explains each change in
   that diff, with its reference. A methodology decision also gets a short
   record in [`docs/decisions/`](docs/decisions/).

Every change to the map is audited against its sources before review.

## Propose a methodology change

Open an issue. Say what the map gets wrong or leaves out, and cite the source
that shows it, by section. Where methodologists disagree, the map presents the
question as debate, so an issue that sets out both sides is welcome.

## How this project is run

Every change starts as an issue and lands through a reviewed pull request,
including changes to the methodology. The rules are in
[`CLAUDE.md`](CLAUDE.md), and the changes are listed in
[`CHANGELOG.md`](CHANGELOG.md).

## Roadmap

| Release | Scope |
|---|---|
| v0.1 | The map with all five frameworks; Atlas (3D, with a text view), Pathfinder and Cards |
| v0.2 | Running analyses on your own data or on published examples, with the exact R code shown; one-group and two-group metafor pathways made runnable through validation tests |
| v0.3 | Network meta-analysis, Bayesian and multilevel models |
| v0.4 | Diagnostic accuracy, prognosis, and a methods advisor |

## License

GPL-3.0-or-later. See [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE).
