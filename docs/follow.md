# Which observation would change our minds?

A short orbit, a longer alias and a nearby eclipsing binary can all explain the first event. All three may predict a dip on the next available night. A later, uneventful visit could be more revealing. Use `missing-light follow` to compare those possibilities, preserve the prediction and inspect what happened. Everything runs locally. No instrument receives commands.

## Try a complete experiment

Run these commands in a [configured checkout](../README.md) with a new private directory. The example creates simulated data. Save the receipt independently at the time you freeze the plan.

```sh
work=../follow-study
uv run --locked python examples/follow_trial.py "$work"
uv run --locked missing-light follow freeze "$work/campaign.json" "$work/forecast" --json > "$work/receipt.json"
key=$(uv run --locked python -c 'import json,sys; print(json.load(open(sys.argv[1]))["forecast"])' "$work/receipt.json")
uv run --locked python examples/follow_trial.py "$work" "$work/forecast"
uv run --locked missing-light follow record "$work/forecast" "$work/return-quiet.json" "$work/quiet" --expect "$key"
uv run --locked missing-light follow record "$work/forecast" "$work/return-partial.json" "$work/partial" --expect "$key"
uv run --locked missing-light follow archive "$work/archive.json" "$work/archive"
uv run --locked missing-light follow timing "$work/timing.json" "$work/timing"
uv run --locked missing-light follow timing "$work/offset.json" "$work/offset"
uv run --locked missing-light follow replay "$work/forecast" "$work/cases-reference.json" "$work/replay" --expect "$key"
uv run --locked missing-light follow replay "$work/forecast" "$work/cases-low.json" "$work/stress" --expect "$key"
```

Each command writes a fresh directory. Open its **report.html** offline. **result.json** includes the plan, full numerical evidence and input digest. Freeze and record also write **forecast.json**, the replayable plan and sequence of returns. Treat all outputs as private. The reports can contain individual fluxes, telescope names and notes. Keep the original inputs too.

1. In **forecast**, inspect the earliest crossing, then **Early crossing**. Preview **Quiet**. Compare the **Close pair** imaging test, which gives the most bits per hour, with **Colour contrast**, which has the largest expected reduction in decision cost. Switch to **Low sensitivity**. The one-step policy now stops and defers.
2. In **quiet**, the short orbit falls from 28% support to about 1.7%. Inspect the exposures with the slider or arrow keys. **Original** reconstructs the first ranking. **Choices** accounts for the visit and remaining budget. Compare **partial**, where losing the middle leaves support at 28%. These are alternative outcomes of the same forecast.
3. In **archive**, find the shifted target dip, a much deeper signal in a second aperture, a quiet interval and the masked gap. In **offset**, inspect the discrepant clocks under **Observers**. Compare with **timing**, where repeated shared events allow a revised prediction.
4. Compare the false dismissals in **replay** and **stress**. The latter deliberately gives the same decision rule worse measurements than it expects. Select a system in **Replay** to see which results each policy used.

## Build a campaign

Use the generated files as exact templates. All plans have `format`, `target`, `kind` (`simulation` or `observation`) and `clock` (`BJD_TDB`). Supply full barycentric Julian dates as decimal strings. Check the time standard, barycentric correction and exposure midpoint convention upstream. A TDB label alone cannot establish those facts.

For `follow/1` give two to ten mutually exclusive `scenarios`, each with a unique `name`, positive `weight` and a boolean `retain` for the decision you are testing. Weights are normalized. Include plausible alternatives. Missing causes, shared systematics and incorrect priors can strongly distort support.

Supply up to 24 `tests` in the order in which you would try them without adaptation. The first feasible one is the earliest baseline. Put dated tests in increasing order of start and place flexible diagnostics at their intended priority. Each test has a unique `id`, `method`, independence `group`, charged `hours` including overhead and `clear` probability of obtaining a usable result given adequate sampling. The model assumes failure is independent of the true scenario. Taking one test closes its entire group. Use the same group for alternatives relying on the same data. The model assumes conditional independence across groups.

| Test type | Additional inputs |
|---|---|
| Photometric visit | `window`, `cadence_s` and ordered disjoint `slots_min` pairs. Give available intervals in minutes relative to the nominal centre. An exposure must fit entirely. Charged time must cover the intervals. |
| Flexible diagnostic | `likelihoods` keyed by outcome, then scenario name. Each scenario's probabilities sum to one before weather losses. Reserve `Unusable` for failure. Use calibrated rates for your instrument. Exact zeros can eliminate a scenario. |

Use the [site and visibility planner](night.md) to check dates, weather assumptions and baseline coverage. Convert usable site intervals to the same barycentric clock before subtracting the epoch. A dated choice closes visits that start before its last interval ends. Flexible diagnostics remain available subject to group and budget. This comparison omits calendar delays, transfer times and instrument conflicts. Recheck actual availability.

### What could a quiet interval tell us?

Each `window` declares the following inputs.

| Field | Interpretation |
|---|---|
| `bjd_tdb`, `aperture`, `band` | Nominal centre, exact prepared table target and passband |
| `duration_min`, `ramp`, `exposure_s` | Total duration, fraction of duration in each ingress or egress from 0 to 0.5, integration time |
| `white_ppm`, `red_ppm`, `decay_min` | Independent per-point scatter, correlated amplitude and exponential decay time |
| `exception` | Fraction of unrelated outcomes, split evenly between detection and quiet. Choose from 0.0001 to 0.4 and check sensitivity. |
| `signals` | One object per scenario name with intrinsic passband `depth_ppm`, fraction of aperture flux supplied by that source `share`, centre `offset_min`, Gaussian timing `sigma_min` and `duration_min`. A zero depth models no dip. |

The detector averages a trapezoid across each exposure and fits depth with a free level and slope. It whitens using independent variance plus an exponential covariance at the actual time separations. At least three complete integrations must fall in each of the before, inside and after regions. A one-sided depth score of at least 3 standard errors counts as a dip at the fixed prediction.

For each scenario, the code projects diluted signals onto the same filter at 81 equal-probability Gaussian midpoint offsets. It averages Gaussian recovery probabilities and mixes in the declared exception rate. The depth error needed for 90% recovery is found by bisection. `matched_ppm` uses the predicted offsets, duration and sampling. `required_ppm` is the ideal aligned limit. Both are uncertainties on **fitted depth**. A null limit means the target is unreachable under those assumptions. Broad or multimodal timing errors may need separate hypotheses. The noise model, Gaussian approximation, discretization and shape all need checking on independent observations.

### Information and loss

`cost` supplies positive `false_dismiss`, `false_keep`, `defer`, `per_hour` and `budget_h`. Losses share one unit. For retained probability mass *p*, the current risk is the smallest of *p* times false dismissal cost, *(1 − p)* times false retention cost and the deferral cost.

- Information is prior entropy minus expected posterior entropy in bits. Divide by charged hours for ranking. The usable-hour column divides by expected usable hours and is undefined if none are expected.
- The suggested next test maximizes current risk minus expected posterior risk minus its time charge. Stop at no positive gain. This greedy rule can miss useful sequences. The information ranking and the loss decision answer different questions.
- Compare equal starting weights, 35% of each clear probability, and double depth error or a halfway mixture toward each outcome's mean probability across scenarios. These are separate stress tests. Recorded measurements always use the returned conditions.

## Record an independent result

A return declares `forecast` equal to the trusted forecast digest, `test`, `note`, `outcome` and `measurement`. Use `Unusable` with null measurement for weather or another failure. For a flexible diagnostic use the planned label and null measurement. For photometry use `Measure`, supply the planned band, actual exposure and three noise fields, and give a `selection`.

A selection gives a [prepared table](ingestion.md) path in `table` relative to the input JSON, a `mask` of cadence IDs and `limits_min` around the declared centre. Check the actual filter and origin yourself. The tool checks the declared return band, aperture and time scale. It drops untimed, flagged, missing and masked samples, rejects duplicate or overlapping integrations and normalizes retained flux by the window median. Do not choose masks, noise or timing after inspecting the dip to favour a prediction.

| Result | Effect |
|---|---|
| Detected or reported outcome | Multiply weights by the corresponding conditional probabilities and normalize. |
| Informative absence | Some scenarios reach 90% power and others fall below it. Use one minus each recovery probability. |
| Weak absence | All powers fall below 90%. Apply the same quiet likelihood with actual sensitivity. |
| Shared mismatch | All powers reach 90% and the event was missed. Inspect possible model failure before interpreting the relative update. |
| Inconclusive | Weather or inadequate sampling keeps the weights unchanged. The visit still consumes time. |

For another return, use the latest output directory and its new digest in both the return and `--expect`. The tool checks the trusted file digest and replays the history. Repeated tests, closed alternatives, over-budget actions and reused table or upstream digests fail. A receipt cannot establish observation independence, authorship or when someone first saw a result. Independently verify provenance and keep the receipts separate.

## Search earlier exposures

An `archive/1` study uses one or more scenarios and up to 24 `searches`, each with `id`, `selection`, `window`, `range_min` and `steps` per side. Zero range and zero steps use a fixed centre. For a grid the best supported shift is exploratory. The one-sided Gaussian tail multiplied by all requested grid points across all windows, including gaps, is capped at one. A bound at or below 0.01 flags a candidate. The bound covers this grid only. It cannot correct previous target selection, tuning or incorrect noise assumptions. A failed search with poor coverage cannot rule out an event. Archive peaks never update campaign weights.

## Audit shared times

A `timing/1` file gives a `reference` with integer `pivot`, `epoch` and `period_days`, a later `predict_cycle`, and individual `records`. Keep observer, telescope, comparison star list, band, time standard, unique source and cycle with each centre. Measurement `sigma_min` and independent `floor_min` combine in quadrature.

The tool checks exact duplicate times, repeated sources and repeat observer submissions per cycle. Multiple observers must connect through pairs with at least two shared epochs. A pair discrepancy above 4 standard errors or a repeated mean offset above 3 stops revision. Relative checks can miss a common clock bias. These thresholds are screening rules.

The fit pools each epoch by inverse variance, increasing its error for excess scatter. A weighted line through at least three distinct epochs estimates a central epoch and period. The output propagates their covariance to the requested cycle with a scatter floor. Ambiguous cycles, timing tension or unresolved future cycles withhold the revision. Investigate clock offsets and transit timing variations before adopting a new ephemeris.

## Compare orders on held-out systems

Use the original forecast and a file with its `forecast` digest and 2–2,000 distinct `cases`. Each has a unique `system`, scenario `truth` and `outcomes` for every diagnostic. Supply independent cases with known outcomes for the alternatives. Missing counterfactuals prevent this comparison. A unique name alone cannot guarantee independence.

Each policy sees a result only after selecting its test. Adaptive uses one-step loss, fixed follows input order until a decision is possible and full budget takes every feasible test in order. Truth is used only for scoring. Inspect individual paths, false dismissals, false retentions, deferrals and charged hours. The paired difference subtracts adaptive loss on each system before averaging. Its standard error assumes independent systems.

The example uses 400 seeded simulated systems per condition. Under matching assumptions the adaptive rule falsely dismisses 3 systems. With degraded sensitivity and the same assumed likelihoods it falsely dismisses 60. These controls expose dependence on calibration. They cannot establish safety for real triage or justify automatically rejecting a candidate.
