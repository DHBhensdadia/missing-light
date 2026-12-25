# Compare transit windows, orbits and pretraining

Given an ephemeris and an observed light curve, how much does each source of evidence change the order of systems sent for review? This CPU experiment compares fixed methods on the same unseen TESS systems. Scores are uncalibrated. Never interpret a ranking as planet validation.

## Try an offline study

From the checkout after installation, choose fresh output names.

```sh
uv run --locked python examples/orbital_trial.py trial
uv run --locked missing-light views fit trial/train.json --save model.json --cache fits
uv run --locked missing-light views score model.json trial/test.json --html orbit.html --json > scores.json
```

The example generates synthetic transits and eclipses at two TESS cadences plus a Kepler sample. Expect 11 supported TESS groups out of 12 and ten known labels. One system has too little coverage. Try it in the report, switch products and compare **All diagnostics** under **Withhold images**. Select **Probes & method** to compare how well the same representation separates mission, cadence and label. Escape returns to the control. Night, Paper and Mono change contrast. System reduced-motion settings apply.

The fit command opens only development files. Keep the test manifest, labels and measurements on the evaluation computer. For a second machine use the same locked checkout, copy the development manifest and its sibling files, and return the model JSON. Rerun the fit command with the same cache after an interruption. A completed fit is reusable when input bytes, implementation and runtime key agree. Interrupted fits restart. Pick a fresh cache after corruption. Use a new save name if the previous output exists. With `--json`, fit emits a receipt with checksum, support, methods and reused stages. Model and cache checksums detect damage. Use trusted local artifacts and verify the returned checksum independently. This format is separate from [portable classifier jobs](training.md).

## Prepare the sample before learning

Freeze the scientific question, period search, extraction and label policy, splits, seed and review capacity first. Keep physical systems together across aliases, nearby contaminated sources and repeated products. Resolve label conflicts upstream. Use the [reference workflow](references.md) to audit related systems. Keep test systems out of pretraining, including unlabelled examples. All development samples, including unsupported ones, contribute to the exclusion list. It checks identifiers, normalized TICs, links, groups and exact numeric time/flux pairs. It cannot infer unknown aliases or detect arbitrary transformations of a series.

Each manifest is UTF-8 JSON with a printable `source` describing provenance and the label definition, plus `records` with 1–512 observations. Training also requires integer `seed` (0 to 2³²−1) and `capacity` (1–512 review slots). Each file is limited to 8 MiB and measurements to 256 MiB per manifest. Use at most 16 TESS product/cadence combinations at evaluation. Example record within a development manifest follows.

```json
{
  "id": "short-37",
  "target": "TIC 37",
  "links": ["TIC 351"],
  "group": "field-37",
  "mission": "TESS",
  "product": "SPOC",
  "cadence": 120,
  "period": 2.45,
  "epoch": 1430.35,
  "hours": 2.7,
  "file": "short-37.json",
  "role": "target",
  "label": 1
}
```

- Give each observation a unique ID. List related stars under `links`, possibly empty. Use a common group for related records with the same mission, role and label. Use one proposed signal per system with consistent ephemerides across products. Align epochs with each observation's time basis.
- Supply cadence in seconds, period and epoch in days, total transit duration in hours. Five durations must fit within the period. Use the actual time coordinates for every exposure.
- Use `target` for TESS and `source` for Kepler with integer labels 1 (review target) or 0 (comparison). Each supervised fit needs at least three supported groups per class. Transfer is optional. Use `unlabelled` with a null label on either mission for the reconstruction pool. Four supported groups enable masked training. Use only `test` in the separate test manifest. Its labels may be null. Kepler test records contribute only to the mission probe.
- Each `file` names a sibling JSON file containing exactly `time`, `flux`, `trend`, `pointing` and `image`. Supply 10–50,000 strictly increasing times and normalized relative flux near unity. Remove bad samples consistently. Keep time gaps. Trend and pointing are aligned finite arrays or null. For instance use normalized raw minus corrected flux and pointing correction magnitude in pixels. Use consistent units and extraction rules throughout.
- Provide a target-centred out-of-event minus in-event difference image (odd square, 3–21 pixels per side) or null. Register images and check the target position before subtraction. Only positive loss contributes. No positive loss means unavailable. No raw images are required by the learner.

## Interpret the comparisons

The [local and global view approach](https://arxiv.org/html/1712.05044) motivates two separate 1D convolutions. Fold around the predicted transit nearest the time span midpoint. Bin the five-duration window and full orbit into 55 and 105 half-open bins, respectively, or 25 and 55 for the coarser test. Preserve medians, counts and empty bins. Require samples inside at least two predicted events and three baseline samples between one and 2.5 durations from centre. A partial event counts. Reported counts describe coverage, not detection significance.

Each seven-bin filter receives observed flux scaled by `asinh(1000 × (1 − flux)) / 3` and a visibility channel. Only the orbit wraps. Six learned tanh responses per view are averaged over observed centres in each of five regions. A logistic readout combines these features. Each system has equal total supervised weight. Full-batch Adam uses 32 steps and a fixed 0.018 learning rate. The simple reference ranks the central depth relative to itself plus a half-orbit dip and a 100 ppm floor. Missing half-orbit coverage can favour this reference.

| Comparison | Interpretation |
|---|---|
| Local, orbit, paired, coarse | Change the view or bin width. Change the period by +1% about the pivot transit or remove phase [0, 0.2) without refitting. Coarse bins are compared only at the original fold. |
| Diagnostic families | Add trend and pointing contrasts and baseline spreads, event depth, scatter and parity difference, and positive-loss centroid offset, peak fraction and RMS radius. Standardize with training measurements and clip to five standard deviations. Require two measured training records per family. A missing family contributes zero to the logit. Compare four separate omission fits with the fixed fit under image withholding. Incompatible images are withheld for changed folds too. |
| Mission transfer | Start from Kepler kernels and readout, then update all weights on TESS. Compare against paired TESS training and a 64-step TESS control. Equal step counts need not imply equal compute. |
| Masked reconstruction | Randomly hide about 20% of observed bins, update each encoder and decoder for 32 steps on hidden targets, then discard decoders and adapt to TESS. Before/after errors use a fixed training mask. Check held-out linear ridge probes against the initial encoder. |

Read the JSON under `conditions`. Each score vector follows `info` order, with nulls for insufficient coverage. Overall TESS rankings average supported products within each system. Each product slice repeats the calculation separately. Check `matched` for the original and changed scores on common support. Unknown labels consume review slots but contribute no metrics. Ties enter average precision together. A tie that would cross capacity is held as a block. A single class yields undefined AP and ROC area. The original overall AP difference uses 200 paired bootstrap draws of labelled systems and reports the 2.5th and 97.5th percentiles over draws with both classes.

Probe ROC areas average scores within system and class. Both cadence classes (≤300 seconds and slower) can occur on one star. Mission and cadence cues can come from coverage, processing or population selection. Small cohorts, repeated comparisons, proxy labels and the single training seed limit interpretation. Inspect controls and collect fresh independent data before choosing a method. When comparing diagnostics, see [ExoMiner++](https://arxiv.org/abs/2502.09790) for a larger-scale study with a different model and sample.
