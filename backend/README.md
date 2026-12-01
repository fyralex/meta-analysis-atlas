# Backend

The API for v0.2 (FastAPI, Python 3.11). It reads the generated map in `spec/`
and holds no rules of its own: `spec/build_map.py` decides what is valid.

| Method | Path | Returns |
|---|---|---|
| GET | `/health` | `status`, whether the R service answers (`r_service`), whether the advisor is on (`advisor`) |
| GET | `/api/v1/map` | the tiers, sources, branches, rules, cross-cutting sections, metrics, methods and cards |
| GET | `/api/v1/pathways` | `count` and `pathways`; filter by any tier (`framework`, `group`, `datatype`, `outcome`, `model`, `method`, `metric`, each written as in the map) and by `status` |
| POST | `/api/v1/meta-analysis/run` | Runs a **runnable** pathway on a study table: the summary, the studies, the studies left out and the R code |
| GET | `/api/v1/meta-analysis/spec` | What a runnable pathway's study table must hold: each column in plain words, with an example, and the checks made |
| GET | `/api/v1/meta-analysis/template` | A CSV template for a runnable pathway: the header and one example row |
| POST | `/api/v1/meta-analysis/import` | Checks an uploaded CSV against a runnable pathway's column spec; returns its studies, ready for `/run`, or every problem with its row, study and column |
| GET | `/api/v1/examples` | The published example datasets: each with its source, number of studies, the runnable pathways it fits, and which have published values |
| GET | `/api/v1/examples/{id}` | One example: its studies (ready for `/run`), where they come from, labels for the interpretation sentence, and its published values with where each is printed |
| GET | `/api/v1/examples/{id}/studies.csv` | The example's studies as a CSV file |

Errors are JSON: `{"code": ..., "message": ..., "fields": [{"path": ..., "message": ...}], "details": {...}}`.
A filter value the map doesn't have is `422 unknown_value`; a malformed request is
`422 invalid_request`. The OpenAPI schema is at `/openapi.json`.

## Running an analysis

`POST /api/v1/meta-analysis/run` takes a pathway (the seven tiers, written as in the
map), an `analysis_type` (`standard`, `cumulative` or `leave-one-out`), `options` and
the study table in `data`. For now it covers the 24 interventional, two-group,
arm-level pathways the map marks runnable: for a binary outcome (decision 0019), inverse
variance with OR, RR, RD and AS, Mantel-Haenszel with OR, RR and RD, and Peto; for a
continuous outcome (decision 0022), inverse variance with MD, Hedges' g (`SMD_G`), Cohen's d
(`SMD_D`), SMDH, SMD1 and ROM, each with common or random effects. The plan builder also has
plans for the 30 two-group pathways with each study's estimate already computed (`Precomputed
estimate`, decision 0023: OR, RR, RD, AS, MD, the four SMDs, ROM, IRR, IRD, IRSD, HR and POR,
common or random effects, all pooled by `rma.uni(yi, sei = sei)`); `/run` refuses them with
`409 pathway_not_runnable` until the map marks them runnable (#199).

```json
{
  "pathway": {"framework": "1. Interventional (effect of an intervention)", "group": "Two groups (pairwise)",
    "datatype": "Arm-level summary data", "outcome": "Binary", "model": "Random effects",
    "method": "IV", "metric": "RR"},
  "analysis_type": "standard",
  "options": {"estimator": "REML", "interval": "z", "level": 95},
  "data": [{"study": "1", "ai": 4, "n1i": 123, "ci": 11, "n2i": 139}, {"study": "2", "ai": 6, "n1i": 306, "ci": 29, "n2i": 303}]
}
```

- **Study table:** one row per study, with `study` (a unique label) and metafor's own argument
  names. For a binary outcome: `ai` and `n1i` (events and people in the intervention arm), `ci`
  and `n2i` (the same in the control arm); counts are whole numbers, `0 <= events <= total`,
  totals at least 1. For a continuous outcome: `m1i`, `sd1i`, `n1i` and `m2i`, `sd2i`, `n2i`
  (mean, SD and number of people in each arm); SDs above 0, each arm at least 2 people, and for
  ROM both means above 0. For precomputed estimates: `yi` (the study's estimate; for a ratio,
  its natural log) and `sei` (its standard error, above 0; for a ratio, of the log), one table per
  metric whose column descriptions say what `yi` holds. There are 2 to 2000 studies. Other columns are ignored. A problem is `422 invalid_data`, with a path
  for each (`data.3.ai`). These rules live in one place, `app/data_spec.py` (#158): `/run`'s check,
  `GET /spec` and `GET /template` all read it. Both GETs take the pathway's seven tiers as query
  parameters and answer `422 unknown_pathway` or `409 pathway_not_runnable` as `/run` does.
- **Options:** `estimator` (REML by default; DL, HE, HS, HSk, SJ, ML, EB, PM and PMM also) and
  `interval` (`z`, the Wald interval, by default, or `knha`, Hartung-Knapp-Sidik-Jonkman) apply to
  random-effects inverse variance only; `level` is a percentage. `GENQ` and `GENQM` aren't offered:
  metafor needs study weights for them. Zero-cell handling can't be changed (decision 0019).
- **Result:** `summary` (estimate, se, interval, z, p, tau2, I2, H2, Q, k, and the prediction
  interval for inverse variance), `ratio_scale` (for OR, RR, Peto, ROM, IRR, HR and POR: the
  estimate and intervals back-transformed from the log scale), `studies` (estimate, variance and weight of each),
  `left_out` (studies the model didn't use, such as studies with no events in either arm for a
  ratio), `steps` (cumulative or leave-one-out rows, on the log scale for ratios) and `r_code`.
- **Interpretation** (`interpretation`, #160): one fixed sentence saying what the pooled result
  means, with its `sources` (Cochrane Handbook sections, metafor's `escalc` page). For example:
  "On average across the 13 studies, the risk of tuberculosis in the vaccinated groups was 0.49
  times the risk in the unvaccinated groups (95% CI 0.34 to 0.70). This is the average of effects
  that may differ between studies, not one shared effect." The optional `labels` (`outcome`,
  `treatment`, `control`; plain text, one line, 60/40/40 characters at most) fill in the words;
  without them it says "the treatment groups" and "the control groups". No LLM writes it, and it
  never says "statistically significant" (Handbook 15.3.2).
- **Funnel plot** (`funnel`, #161): each study the model used as a point (`yi`, and `sei`, its standard
  error), the centre of the 95% region and a caption with its sources (Cochrane Handbook 13.3.4.2 to
  13.3.4.5). The centre is the common-effect estimate (decision 0020): for a random-effects result
  the R service makes a second fit with `method = "EE"`, which the R code shows with `funnel(ce)`.
  The region is centre ± 1.96 × SE, always 95%. No test for asymmetry is run. The two fits are
  one analysis: if the common-effect fit fails, `/run` fails with the same error as the main fit,
  since both read the same data and a failure there means something is wrong.
- **R code:** rendered from the plan that ran, so it can't differ from it. It is shown only: the
  backend never runs it, and the R service accepts plans, not code (decision 0018).
- **Errors:** a pathway the map doesn't have is `422 unknown_pathway`; one that isn't runnable is
  `409 pathway_not_runnable`, with `details` giving its `status` and `milestone`. An option that
  doesn't apply is `422 invalid_option`. A fit that fails inside metafor is `422 analysis_failed`.
  An R service that doesn't answer is `502 r_service_unavailable`.

## Uploading a CSV

`POST /api/v1/meta-analysis/import` takes a multipart form: the pathway's seven tiers as
separate fields, and `file`. The file is read with Python's `csv` module (R never sees it)
and checked against the same column spec as `/run`, so a file that passes here passes there.

- **The file:** UTF-8, with or without a byte-order mark; separated by commas, semicolons or
  tabs (the header decides); columns in any order; other columns are ignored and listed in
  `ignored_columns`; blank lines are skipped. At most 2 MB.
- **Problems** are `422 invalid_data`: a missing or repeated column under `file.columns.<name>`;
  a study's problems under `/run`'s paths (`data.3.ai`), each message naming the file's row, the
  study and the column ("Row 5 (Aronson 1948), column ai: Must be between 0 and n1i (123).").
  Thousands separators (`1,234`) and a file that isn't UTF-8 text get their own messages.
- **Size:** the backend reads at most 2 MB of the file. In the Docker Compose stack, nginx refuses
  a request over 3 MB before it reaches the backend, with `413` and the same JSON shape
  (`code: too_large`); a host without that proxy needs its own limit (#168).
- **Nothing is kept** (decision 0006).

## Examples

Each published example is a folder in `backend/examples/<id>/` (#162):

- `studies.csv`, in its table's column spec (`table` in `example.json`), read through the same
  check as an upload;
- `example.json`: `title`, `summary`, `description`, `source` and `data_from` (citation and
  URL), optional `labels`, and `published`: for each pathway, where the values are printed and
  each value as printed (`quantity` such as `summary.estimate` or `ratio_scale.ci_lower`, `value`,
  `places`), with the confidence `level` the source prints at (95 when not given) and its
  between-study variance `estimator` when that isn't REML (DerSimonian-Laird for Curtis's data).

The pathways an example runs with aren't listed by hand: they're the map's runnable pathways
whose table is the example's. The validation tests read the same files: the data, and each
published value checked to half a unit in its last printed place. So Casebook, Proof and the
tests can't disagree. Loading refuses an example whose id isn't its folder's name, whose data
fail the upload check or carry extra columns, whose published values are for a pathway it
doesn't fit, or that names an estimator for a pathway without random effects.

Published values may be for a pathway the plan builder supports that the map doesn't make
runnable yet, so the validation tests can check them first (as they did for #198). An example
that runs with no runnable pathway is loaded and checked, but not listed or served (404) until
the map makes one of its pathways runnable. Five examples are listed today; the five with
estimates already computed (#199) wait for the map PR that makes their pathways runnable.

The examples are the BCG vaccine trials (`metadat::dat.bcg`), the beta-blocker trials of
Yusuf et al. 1985, table 6 (`dat.yusuf1985`), Rothman et al.'s Table 15-1 (from the metafor
project's analysis page), and, for a continuous outcome (#198), the stroke-unit trials of
Normand 1999 (`dat.normand1999`; REML values for MD, Hedges' g and ROM) and the elevated-CO2
comparisons of Hedges, Gurevitch & Curtis 1999 (`dat.curtis1998`; ROM with
DerSimonian-Laird). With each study's estimate already computed (#199), each example fits
only its own metric's table: the purine-analogue trials of Steurer et al. 2006
(`dat.steurer2006`; log HRs as printed, common effect, the page's meta package output under
RevMan 5 settings), the writing-to-learn studies of Bangert-Drowns et al. 2004
(`dat.bangertdrowns2004`; Hedges' g, REML), the brain-image experiments of Michael et al. 2013
(`dat.michael2013`; MD, REML, printed to 2 decimals), and Hart et al.'s warfarin trials 1999
as escalc() estimates (`hart1999_irr` and `hart1999_ird`; log rate ratio and rate difference,
REML). Where metadat gives variances, the CSV holds their square roots to 10 decimals: at 6,
Bangert-Drowns' Q misses the printed value by more than half a unit (owner, #199). The files from metadat were written by R, and a validation test checks
each still equals its source. metadat's pages are built with metafor 5, so their ROM values
include escalc's default bias correction (decision 0022).

## Proof data

When `ATLAS_PROOF_OUT` names a file, the validation run (`pytest -m integration`) writes the
Proof page's data there (#163); `scripts/check.sh` writes `frontend/public/proof.json`
(git-ignored); CI keeps it as the `proof` artifact and, at a release tag, attaches it to the GitHub
release, from which Pages builds the Proof page (#167). For each runnable pathway it lists every
test `RUNNABLE` in `spec/build_map.py` names for it:

```json
{"version": 1, "passed": 24, "total": 24,
 "run": {"date": "...", "r": "4.5.3", "metafor": "5.0.1", "python": "...", "commit": "...", "uncommitted_changes": false},
 "pathways": [{"pathway": {"framework": "...", "model": "Common effect", "method": "IV", "metric": "OR", ...},
   "status": "passed",
   "checks": [{"test": "backend/tests/test_validation.py::...", "kind": "r_code", "dataset": "bcg",
     "dataset_label": "BCG vaccine trials", "outcome": "passed",
     "tolerance": "relative difference under 1e-10 (absolute 1e-12 near zero)", "level": null,
     "values": [{"quantity": "estimate", "ours": -0.436139..., "compared": -0.436139..., "passed": true}]}]}]}
```

- `kind` is `published` (values printed by metafor's reference pages or the metafor project's
  analysis pages), `by_hand` (metafor called directly in the
  test) or `r_code` (the R code `/run` shows).
- `dataset` is `bcg` (the BCG example), `double zero` (the same with one study that has no
  events in either group; the binary by-hand checks run on both), or, for a published-value check, the
  example it runs on (`yusuf1985`, `rothman2008`, `normand1999`, `curtis1998`, and for #199
  `steurer2006`, `bangertdrowns2004`, `michael2013`, `hart1999_irr`, `hart1999_ird`;
  `PUBLISHED_ON` in `backend/tests/proof.py`, #185, #198). The continuous pathways' checks run on
  `normand1999` (by hand, and the R code: `R_CODE_ON`). The precomputed pathways' by-hand and
  R-code checks name their data set last in their id (`bcg`, `normand1999`, `hart1999`,
  `steurer2006`). A test the
  file can't place on a data set stops the run rather than being guessed.
- `level` is the confidence level (%) a published-value check ran at, as its source prints
  (Rothman's Table 15-1 at 90); it is `null` for the other kinds, and for a check that didn't run.
- A named test that didn't run is `missing`, never a pass; a test `RUNNABLE` doesn't name isn't
  listed. A pathway is `passed` only if every check passed, compared at least one value, and every
  value passed. Each run first deletes the last run's file, so a run that stops early leaves none.
- The versions come from the R service's `/health`; if it can't be asked, they are `null`, not
  guessed.

## Settings

| Variable | Default | |
|---|---|---|
| `ATLAS_SPEC_DIR` | the repository's `spec/` | where `map.json` and `cards.json` are |
| `ATLAS_EXAMPLES_DIR` | `backend/examples` | the published example datasets |
| `R_SERVICE_URL` | `http://localhost:8000` | the R service (`r_service/`) |
| `ATLAS_CORS_ORIGINS` | none | comma-separated origins allowed to call the API from a browser |

## The frontend's client

`frontend/src/api/client.ts` calls this API with types generated from its OpenAPI schema
(`scripts/api_types.py` writes `frontend/src/types/api.ts`; `scripts/check.sh` fails if it isn't
current). It calls the API at `VITE_API_BASE`, set when the frontend is built; empty, the default,
means the same origin, as behind the Docker Compose stack's nginx. For `npm run dev`, set it to
the backend's address (`VITE_API_BASE=http://localhost:8080`, with `ATLAS_CORS_ORIGINS` allowing
the dev server's origin).

## Running it

```bash
.venv/bin/uvicorn app.main:app --app-dir backend --port 8080
docker compose up --build        # with the apps and the R service, at http://localhost:8080
```

Its tests run with the map's: `.venv/bin/pytest` (and `scripts/check.sh`). The default run
leaves out the validation tests (`@pytest.mark.integration`), which compare `/run` with metafor
run directly and with the values on metafor's reference pages; `scripts/check.sh` starts the R
service and runs them. By hand:

```bash
(cd r_service && R_SERVICE_PORT=8000 Rscript run.R) &
R_SERVICE_URL=http://localhost:8000 .venv/bin/pytest -m integration
```
