# What else could change the light?

Use `missing-light light` to follow a signal through the orbit or compare different silhouettes on the same observed exposures. Both studies work offline on prepared photometry. They report conditional measurements and model preferences. Neither establishes the identity of a companion.

## Run the experiments

From a [configured checkout](../README.md), use a new private folder.

```sh
work=../light-study
uv run --locked python examples/light_trial.py "$work"
for case in phase binary twins profiles
do
  uv run --locked missing-light light "$work/$case.json" "$work/$case" --json
done
```

Open **report.html** in each output directory. Keep it with **result.json**, the input JSON and original tables. The command prints a receipt with the result SHA-256. The result contains the input study and table digests, accepted samples, model fits and diagnostic exclusions. Both exports include private data. Each run requires a fresh destination.

- In **phase**, select a bin and expand the exposures behind it. Inspect the corrected value and model, then switch to residuals. The [generator](../examples/light_trial.py) injects amplitudes of 330, 121, 180 and 720 parts per million (ppm), plus independent 4.7-day stellar variability. All four components should survive the two trends. Try the same experiment with the supplied rotation period set to the orbital period. The harmonics become inseparable.
- In **binary**, compare depths and timing offsets. Select a point and open Measurements to inspect that eclipse. Seven pairs place B about 0.475 cycles after A. In **twins** the two depths agree within uncertainty. A and B keep their positions.
- In **profiles**, compare the projected ring and the free disk for Broad wings on the same cadences. Inspect the residuals and compare the score gaps in Sensitivity. Visits shows a repeated trailing shape in the first two windows. The bright crossing favours a spot, the camera event favours a recovery and the shared signal favours comparison light.

Select points by tapping or use the slider with the arrow keys. Night, paper and monochrome views use identical numbers. Reset restores starting selections while keeping your display choice.

## Prepare a study

Use a copy of the corresponding generated input as a template. Set `kind` to `simulation` or `observation`, `target` to the exact prepared aperture name and `clock` to `BJD_TDB`. Give full barycentric mid-exposure dates as decimal strings. Verify the time standard and reference before use. Supply [prepared tables](../src/missing_light/evidence.py) with TDB time offsets in days. Paths are relative to the study. Missing times or flux, nonzero quality and user-masked cadence identifiers are excluded. Supply the true exposure length in seconds and the scatter of one exposure in ppm. Check contamination and aperture changes independently.

### Orbit and eclipse pairs

A complete `orbit/1` study looks like this.

```json
{
  "format": "orbit/1",
  "kind": "simulation",
  "target": "Field 24",
  "clock": "BJD_TDB",
  "table": "phase-flux.json",
  "mask": [],
  "epoch": "2457900",
  "period_days": 3,
  "widths_min": [180, 144],
  "phase_b": 0.475,
  "flat_b": 0.55,
  "rotation_days": 4.7,
  "exposure_s": 480,
  "noise_ppm": 120
}
```

A is centred on the given epoch. Supply total first-to-last contact durations in order, B's phase and the fraction of B's duration at full depth for the global model. Use null for unknown rotation. This leaves stellar aliases untested. Give a nearby epoch, at most 127 periods of observations and separated, resolved events with local baselines.

**Orbital fit.** Normalize by the retained median. Exclude data within 0.65 A durations plus half an exposure of each A centre. Fit the remaining individual samples jointly with a linear or quadratic baseline, optional stellar rotation and its first harmonic, and the following orbital terms. For orbital angle θ measured from A, the model in ppm is

```text
− illumination × cos θ + quadrature × sin θ
− ellipsoidal × cos 2θ − occultation × eclipse B profile
```

Sinusoids include exact exposure attenuation. The B profile is an integrated trapezoid. Its assumed shape can bias other terms. The fitted coefficients, design order and covariance are in the result. The displayed 120 phase bins summarize the fit and let you inspect contributing cadences. Bars use residual scatter floored at the stated noise, divided by the square root of the bin count.

Require at least three sampled orbits over two periods, 40 retained points and 10 of 16 occupied phase intervals. A stellar harmonic within half a frequency resolution element (0.5 divided by the observing span) suppresses the corresponding orbital term. B needs at least five samples over three cycles at more than a quarter of the nominal loss. Partially measured B can enter as a nuisance term. Singular models are withheld.

A component must exceed three standard errors, keep its sign after deleting each orbit and improve the fixed-noise Bayesian information criterion by more than ten. Use the larger of the scatter-adjusted regression and orbit jackknife errors. Require a positive occultation and agreement in sign and support across baseline orders. These are screening criteria. Reflection and thermal emission can share the cosine. Quadrature can include beaming or a displaced hotspot. The second harmonic can contain stellar activity. No albedo, temperature or dynamical mass follows directly.

**Local eclipses.** Measure each eclipse independently within 1.35 nominal durations using a local linear trend, exposure-integrated contacts and an uncertainty allowance for scatter and short-lag correlation. The local fit does not fix the full-depth fraction. Inspect poor fits, missing samples and the stated epoch separately. A sequence is called deeper only if at least three pairs share the same depth ordering and their weighted difference exceeds three standard errors after allowing for excess scatter. Review period aliases, blending, secular evolution and contact binaries separately. No stellar identity is assigned.

### Transit silhouettes

For `profiles/1`, set `radius_ratio` and `impact` in stellar radii and supply 1–32 nonoverlapping visits from distinct observation products. Use a single visit for an isolated event. Each entry follows this example.

```json
{
  "name": "Tail north",
  "bjd_tdb": "2457900",
  "duration_min": 105,
  "exposure_s": 120,
  "noise_ppm": 95,
  "selection": {"table": "window0.json", "mask": [], "limits_min": [-260, 260]},
  "control": null
}
```

The limits in minutes are relative to the expected centre. Allow at least five samples more than 1.55 durations before and after, five within 0.4 durations, and 30–900 samples in total. For a comparison provide a different `target` and its `selection` in `control`, matching the same cadence identifiers and times. A shared shape can be instrumental. Check the images and background too.

[Shape models](../src/missing_light/light_shapes.py) average 17 midpoints per exposure and scan shifts up to 0.12 nominal durations. The finite comparison includes uniform disks with alternative radii and speeds, trapezoids, unequal slopes, a rectangular head convolved with leading or trailing exponential loss, an in-transit brightening, a second translated dip and a projected annulus. The annulus has inner radius 1.3, outer radius 2 or 2.7 planet radii, projected axis ratio 0.55 and opacity 0.65. It excludes the opaque planet's area. Instrument controls include a step, impulse, exponential recovery, disk plus step and optional comparison light.

Each family retains the best admissible model with a linear and quadratic continuum. The score is χ² plus the number of fitted linear coefficients times log(sample count), plus twice log(number of tried templates in the family). This grid penalty is a heuristic. Scores compare models within the same visit and trend. Require a margin of at least ten, each fitted signal amplitude above five conditional standard errors, reduced χ² below four and absolute adjacent residual correlation below 0.5. Unresolved residual correlation withholds a preference. Require both baselines to agree. Repetition requires at least two such visits supporting the same unusual family.

A trailing shape cannot establish dust composition. An extra dip does not test a bound moon orbit. A ring-shaped fit depends on the assumed chord, opacity, stellar intensity and timing. Distinct files can still share a systematic error. Repeat with independent epochs, different stellar models and target-specific injection tests before considering follow-up.

## Background

[Optical phase curves](https://arxiv.org/abs/2001.10580) · [TESS eclipsing binary catalogue](https://archive.stsci.edu/hlsp/tess-ebs) · [Asymmetric events](https://arxiv.org/abs/1903.11071) · [Projected rings](https://arxiv.org/abs/astro-ph/0409506) · [Spot biases](https://arxiv.org/abs/1306.0739) · [Moon reanalysis](https://arxiv.org/abs/2312.03786) and [response](https://arxiv.org/abs/2401.10333)
