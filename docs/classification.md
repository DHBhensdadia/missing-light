# Classifying a signal on a new system

A periodic dip can look like a planet even when a different star supplies the missing light. Train separate models for the shape of the signal, its location and whether it represents a repeatable signal or an artifact. A score describes agreement with a particular reference population. It cannot confirm a planet.

## Run a controlled example

From the checkout in the [locked environment](../README.md), choose unused paths outside the repository.

```sh
python examples/signal_classes.py ../signals
missing-light classify fit ../signals/development.json --save ../signals/model.json
missing-light classify score ../signals/model.json ../signals/test.json --html ../signals/audit.html --json > ../signals/scores.json
missing-light classify score ../signals/model.json ../signals/new.json --html ../signals/new.html
```

The example generates 360 training records, 180 calibration records, 400 detected test signals and 12 upstream misses. The planet-like share of detected test signals is 5%. The unlabelled file is a subset of this example for demonstration only. The distributions are deliberately simple. Simulated precision cannot be transferred to a survey.

**Start with a discrepancy.** Open the audit offline. Select a band where the predicted circle and observed diamond are separated. Read the supporting counts. Choose a signal and switch from Cause to Location using the linked decision. The same signal stays selected. Use **Inspect measurements** to compare raw, calibrated and reported scores. Close the dialog to return. **All signals** clears the band and population filters.

**Examine errors.** Change Method to compare rules, natural training, class weighting and balanced draws. Population filters the diagram, available signals and Brier score. **Decision errors** and **Review budget** cover the full file. The former includes missed, unavailable and abstained decisions. The latter lets you inspect each threshold on a precision–recall curve and open an individual queued case. The chart is descriptive. Do not optimize a production cutoff on this test.

**Score new systems.** Use an empty labels object on each new row. All supported questions still receive ranked class scores. Measurements with missing offsets retain morphology scores. Without labels, observed rates stay empty.

## Prepare independent files

Start from the generated JSON. Each input is limited to 8 MiB. Use trusted local files and store reports privately. Files contain identifiers, imported labels, measurements and inferred probabilities. The model contains fitted parameters, source information and hashed exclusion keys. A checksum detects accidental changes. It does not authenticate the producer.

The fit file contains `source`, two arrays of records named `train` and `calibrate`, an integer `seed` from 0 through 2³²−1, a score `threshold` from 0 through 1, an integer review `capacity` from 1 to 12,000 and a `priors` object. Supply a complete, positive deployment mix summing to one for each task you want to adjust, for example `{"cause":{"planet-like":0.05,"stellar eclipse":0.25,"other":0.70}}`. Omit a task to retain its calibration proportions. Freeze all settings before inspecting final scores. The scoring file contains only `source` and `records`.

Each array holds 1–12,000 records. Use at most 16 predefined subgroup names per array. A minimal scored example looks like this.

```json
{
  "id": "signal-07", "target": "star A", "links": ["star B"],
  "group": "field-12", "segment": "short cadence",
  "features": {
    "depth_ppm": 2200, "period_days": 3.25, "hours": 2.3,
    "snr": 24, "events": 5, "ingress": 0.13, "offset_sigma": 6.2
  },
  "labels": {"cause": "planet-like", "location": "neighbour"}
}
```

- Give every signal a unique ID. A target may have many signals. Put all related stars, aliases, reductions, parents and injected variants in one group. Include known neighbours in `links` (up to 48). First [audit the underlying observations](references.md). The command rejects overlap across roles in IDs, stars, links, groups and exact normalized measurement vectors. These checks cannot detect undisclosed aliases or near duplicates. A historical claim may group systems but must never be a feature.
- Use `features: null` only for an upstream miss. Keep a known reference label when possible. A measured record needs aperture depth in ppm, proposed period in days, total duration in hours, nonnegative signal-to-noise ratio and an integer number of events. Measure everything without using the reference label.
- Optional inputs include `impact` in stellar radii, `ingress` divided by total duration, `asymmetry` as the square root of the positive improvement in chi squared for an asymmetric profile, `noise` as the correlated-noise inflation factor, `dominance` as the largest absolute single-event SNR divided by aggregate SNR and `offset_sigma` as offset significance. Use null or omit an unknown optional value. Ensure definitions match across roles. Different instruments or reductions may require retraining.
- Use `missing-light classify project contacts.json` to obtain a target and measured feature object from a supported [contacts/1 report](contacts.md). Use the input depth and its pooled SNR, observed event count and medians of measured durations, ingress fractions, asymmetry and noise. Supply the grouping, identity, segment and independent labels separately. The projection does not invent positional information.
- Each label can be absent or null. Cause accepts `planet-like`, `stellar eclipse` and `other`. Location accepts `target` and `neighbour`. Reliability accepts `signal` and `artifact`. A generic false positive does not resolve any of these by itself. In particular, never map every rejected object to an artifact. Declare the meaning, date and limitations of the references in the source record.

## Training and calibration

Use `classifier/1` JSON on the same software revision. No executable object is loaded. For each task use only rows with measurements and a known label for that task. Require at least five distinct training groups and three separate calibration groups per class. An unsupported task is unavailable. A run with no supported task fails. Keep a separate tuning population if changing settings. Scoring a test set repeatedly to tune a model invalidates its independence.

1. **Rules.** An SNR below 7, fewer than two events, noise inflation above 2 or dominance above 0.9 flags a weak signal. Weak or asymmetric (above 4) shapes go to other. Otherwise depths over 40,000 ppm or ingress fractions over 0.38 suggest an eclipse. For reliability the weak flag alone suggests an artifact. For location the boundary is three offset uncertainties. The leading heuristic gets logit 2, others zero. These are simple comparators.
2. **Learned models.** Location uses offset significance and SNR and requires an offset. Cause and reliability exclude the offset. Impute optional values using training medians only. Drop columns entirely absent in training. At each of 24 rounds fit a depth-two vector tree to the softmax residuals using 15 marginal quantile cuts, diagonal curvature, unit leaf regularization and at least five samples per child. Shrink by 0.18 with an unscaled update cap of two. Natural weights give each signal equal mass. Inverse-frequency weights give each class equal mass. Balanced draws resample each class with replacement using the seed.
3. **Calibration.** Add the log ratio of calibration to effective training proportions to each learned class logit. Fit a scalar inverse temperature in [0.1, 5] on separate calibration labels by minimizing log loss. The rules use the same fit without prior correction. Report raw, calibrated and deployment probabilities. To adjust for deployment, multiply the calibrated probabilities by deployment share divided by calibration share and normalize. This assumes stable within-class measurements. A small or biased calibration sample can worsen performance. Compare [temperature scaling](https://proceedings.mlr.press/v70/guo17a.html) and [label shift](https://proceedings.mlr.press/v80/lipton18a.html).

## Interpreting the audit

The `classification/1` report links per-method predictions to input row indices. Vectors follow the stated class order. Sort the final `p` vector to rank alternatives. A decision needs a unique maximum at or above the fixed floor. Missed signals, unsupported questions and low-confidence abstentions are counted separately. Unknown truth is excluded from scored metrics and retained in the workload.

The multiclass Brier score is the mean sum of squared errors against one-hot labels. Lower is better. The ten probability bands are left-inclusive, with 1 included in the last. Counts refer to labelled scored signals. Group counts help expose dependence. The diagrams and Brier scores condition on the stated sample. They are descriptive and carry no population confidence guarantee.

Class precision divides correct calls by all calls to the class among labelled rows. Recall includes abstentions in its denominator. End-to-end recall also includes upstream misses and unavailable questions. Average precision sums the precision at each distinct score times the gain in recall, processing equal scores together. No positive cases means undefined average precision.

Review is a separate one-class ranking over all scored rows, including those without labels. Select scores above or equal to the floor in descending order. Stop before a tied block that would exceed capacity. Give the known-label precision and the bounds obtained by assigning every unknown outcome each extreme. Compare floors 0, the chosen floor and 0.9 without changing the saved model.

To compare an equal class mix with deployment, weight each labelled row by the desired class proportion divided by its observed proportion. Report precision for the same selection, then reapply the queue to the projected population at the same review share. This second load is expected mass and may be fractional. Missing classes preclude projection. Selection bias, instrument shift and unreliable reference labels can invalidate either comparison. Keep the search, source evidence and physical interpretation separate.
