# Replay model decisions against dated evidence

Use this offline experiment to investigate a binary question about previously located periodic dips. A system can receive several scores and still have no defensible answer. The **System** view compares shapes, score changes and shared acquisitions. **Cohort & risk** shows which systems received an answer and where another model or another observation changed it.

## Reproduce the example

From a [configured checkout](../README.md), use a fresh output directory. All example dates are simulated.

```sh
uv run --locked python examples/replay_trial.py replay-demo
uv run --locked missing-light replay freeze replay-demo/snapshot.json --save replay-demo/frozen.json --html replay-demo/before.html
uv run --locked missing-light replay verify replay-demo/snapshot.json replay-demo/frozen.json
uv run --locked missing-light replay reveal replay-demo/frozen.json replay-demo/outcomes.json --html replay-demo/after.html
```

Open the two HTML files locally. The first contains only the frozen evidence and model outputs. In the second, open **Cohort & risk**, choose the **magnitude · faint** pixel warning and inspect the changed calls. The simulator reverses the centroid association in faint test systems on purpose. It also leaves some systems without follow-up. This tests the ability to find a failure. The rates have no astronomical interpretation.

The main tree uses all eligible training systems. The matched table on each system shows the baseline actually used in each comparison. A plus denotes a score at or above 0.5. Move the offset slider to see whether a small joint change can cross that cut. The diamond indicates the positive side even when a printed score rounds to 0.500. Reset restores the initial selection and keeps the display choice. Sliders support the arrow keys, Home and End.

Use `--json` on any command for the complete result. Files are created exclusively. If writing HTML fails after freezing, the saved record may already exist. Verify it before proceeding. Each input and frozen file is limited to 8 MiB. Reports contain identifiers and measurements. Keep them private.

### Comparing archived scores

New freezes use `model-replay/2`. The background median uses integer bin indices strictly outside ±7 tenths of a duration. Version 1 applied a floating-point comparison that could include the positive boundary alone. This can change feature values, nearest neighbours, scores and abstentions. Verification uses the version in the saved record. To compare methods on corrected measurements, freeze the same snapshot to a new path and reveal the matching outcomes again. Keep the original receipt and report the version alongside comparisons.

## Prepare an actual study

The [generator](../examples/replay_trial.py) is an executable schema example. Keep the input snapshot and sibling catalogue unchanged. Save the exact software revision and environment. Decide the task, sample, cutoff, measurements, possible domains and acquisition identities before examining later results. Separate custody of outcomes and a dated external copy of the frozen checksum are advisable for a real blind study.

Use UTF-8 JSON, exact field names, finite numbers and calendar dates in `YYYY-MM-DD`. Treat the cutoff as inclusive through the end of the stated day. Events on that day cannot establish later truth. Use a common time standard throughout.

| Snapshot field | Meaning |
|---|---|
| `task` | One binary question. Define positive, negative and the adjudication procedure consistently. |
| `cutoff`, `seed` | Last allowable information date and an unsigned 32-bit seed. |
| `catalogue` | Object with `kind`, `release`, `available`, `file`, `sha256`, `gaps`. Supply a sibling file name and its lowercase SHA-256 over the original bytes. Use `snapshot` for an archived release, `simulation` for synthetic data and `partial` for an incomplete reconstruction. Only partial studies take a nonempty array of specific gaps. |
| `records` | One row per independent system. At most 1,200 systems, including 1–400 queries. |

Each row has `id`, `group`, `target`, `links` (aliases and neighbours), `sector`, `detector`, `product`, `stellar`, `label`, `flux`, `pixels`, `repeat` and `resolved`. The four observing descriptors are strings. Use canonical names. Use short alphanumeric IDs beginning with a letter or digit. Periods, underscores, colons, plus and minus signs are allowed after the first character.

A query has `label: null`. A reference label contains `value` (positive, negative or ambiguous) and `available`. Ambiguous systems are retrieval examples only. Each fitted comparison needs six usable development systems of each binary class. Never place another reduction, a linked neighbour or a copied dip across rows. The reader checks normalized TIC names, aliases, system identifiers, shared acquisition identifiers, rounded profiles and rescaled shapes with matching masks. Undeclared links and approximate copies can escape detection.

All measurements include `observed`, `available` and `roots` (one to eight raw acquisition IDs). Use the availability of the **last required input**, including the reduction, ephemeris and calibration. For a combined profile record the last contributing observation. A partial reconstruction still rejects future inputs. If only a current catalogue survives, use a modern cutoff and disclose the lost history. A current row update cannot establish an earlier label.

| Measurement | Required content |
|---|---|
| `flux` | `period_days`, duration `hours`, exposure `cadence` in seconds, `magnitude`, fractional `contamination`, typical per-bin `noise_ppm` and `loss_ppm`. Fold around the supplied mid-event time. Use 31 median losses in parts per million relative to unit baseline at −1.5 through +1.5 durations in 0.1 steps. Empty bins are null. Dimming is positive. |
| `pixels` | Displacement `x`, `y` and standard errors `sx`, `sy` in pixels, correlation `rho` in [−0.999, 0.999]. Repeat flux roots when the image uses the same exposures. |
| `repeat` | Independently measured `depth_ppm` and positive `error_ppm` in the same convention. |
| `resolved` | Signed `contrast_sigma`, a target versus alternative measurement in standard-error units. Document the sign and instrument in the study design. |

Use null for unavailable optional measurements. Repeat and resolved observations require fresh acquisition IDs. Exposure IDs represent the observations underlying the evidence, including alternative processing of the same data. Document any shared calibration or other dependence separately.

## Reveal and audit

A separate file has `snapshot` (SHA-256 of the exact input JSON bytes), `as_of` and `outcomes`. Each later entry has the query `id`, `label` (positive, negative or ambiguous), `available`, `basis` (independent or proxy), `source` and `roots`. Availability must follow the cutoff and be no later than the reveal. Omit unobserved cases. Independent outcomes must have disjoint raw evidence from all study measurements and every other outcome. Only independent binary outcomes contribute to added-evidence estimates. The proxy view can evaluate the flux classifiers alone.

The catalogue is an opaque, checksum-bound provenance file. The commands cannot authenticate its dates, label quality or your independence declarations. The snapshot supplies the derived features and measurements. Verification reruns fitting and checks the complete frozen record in the same numerical environment. Different numerical libraries may change low bits. A checksum can detect changes against a trusted copy. It cannot prove that the experiment was blind.

## Read the estimates

- **Physical comparisons.** Fit a local level, slope and depth with an exposure-integrated box or a limb-darkened disk template. The disk grid uses [two chords](../src/missing_light/transit_kernel.py), radius ratio 0.08 and durations scaled by 0.8, 1 or 1.2. The quoted errors condition on shape and a common bin noise. No covariance between time bins is fitted. Missing shape support, nonpositive depth or excessively long exposures prevent scoring.
- **Retrieval.** Match log period, log duration, log depth, wing fraction, asymmetry and relative disk residual. Take one closest reference per class. Scale differences by development interquartile range divided by 1.349 with [feature-specific floors](../src/missing_light/replay_features.py). The fifth-neighbour support distance also includes magnitude, log cadence, log noise and contamination. Its fixed limit is the higher empirical 95th percentile of development distances with self excluded. A larger distance triggers abstention. An unseen detector can still have familiar measurements.
- **Disagreement.** Ridge logistic readouts of the two template fits, a boosted tree ensemble and a small neural network share flux. Extra trees take one more measurement each. These are experimental scores. Agreement gives no independent confirmation. For the pixel sweep, move one coordinate by up to two standard errors and move the other along its conditional mean under a joint Gaussian. Recompute the Mahalanobis distance from zero and rescore at fixed flux. This tests local sensitivity, without establishing a cause or host identity.
- **Risk.** The policy answers with the flux tree at 0.5 inside support. The exploratory curve orders all scorable systems by distance or by uncertainty `1 − |2s − 1|`. Enter ties together. Coverage divides admitted systems by all systems in the selected domain. Risk divides errors by admitted systems with binary truth on the selected basis. The Wilson interval is nominal 95%. The separate bounds assign all unknown calls first correct, then incorrect. Follow-up may depend on the prediction.
- **Paired changes.** Within each source use the same training stars for the tree, network and augmented tree. Evaluate the same independently labelled, scorable queries with that source, including those outside support, before abstention. Gain is fixes minus harms divided by pairs. The percentile interval uses 4,000 whole-system resamples and is withheld for constant differences. The exact two-sided McNemar test conditions on changed calls. A net gain per acquisition divides net fixes by the number of fresh roots, if any. Different sources can have different cohorts and costs. Avoid comparing them as a single ranking.
- **Reversals.** The report flags a positive pooled accuracy change and a negative within-group change against the corresponding flux tree. Thresholds are magnitude ≥12 and contamination ≥20%. Other cuts use observing year, sector, detector, exposure, product and stellar class. Groups overlap and follow-up may be selective. Small strata and repeated comparisons can give misleading signs. Alerts are prompts for investigation.

This command neither validates planets nor promotes a model for deployment.
