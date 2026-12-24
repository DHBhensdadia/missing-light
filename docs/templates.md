# Separating transit signals

Can a second clock explain a dip during a known transit? Will the same clocks predict a visit that was left out? The local `templates` command compares limb-darkened profiles and boxes on identical measurements, then tests a possible second signal. All times are midpoint JD TDB. The result is a set of candidate explanations for one target.

## Try two overlapping signals

Run from the checkout after [installation](../README.md). Use new output paths. Keep the reports private because they include observation data.

```sh
uv run --offline --no-sync python examples/transit_pair.py ../pair
uv run --offline --no-sync missing-light templates ../pair/search.json \
  --save ../pair/prediction.json --html ../pair/training.html
```

The first two visits contain simulated periods of 0.5623 and 0.9314 days. Inspect the training report before using the later visit.

1. Select **Next overlap** to locate a shared exposure. Switch signals. The date stays pinned when it falls in both views. A diamond marks a sample in both fitted shapes. Use an arrow key on the exposure slider to move in folded time. The readout gives the original normalized flux and uncertainty.
2. The upper plot subtracts the other fitted signal and visit level. The lower plot also removes the selected transit. The two plots share a scale. The solid model averages over the selected exposure length. The dashed trace shows what an instantaneous measurement would see.
3. Change **Visit** to inspect support at the shared period. In **Compare fits**, compare the single-signal estimate with the midpoint box, the independent visit maxima, residual alternatives and harmonic fits. Candidate periods from the same residual search compete for one additional signal.
4. Keep the frozen file and the original inputs. Run the later visit separately.

```sh
uv run --offline --no-sync missing-light templates ../pair/search.json \
  --reveal ../pair/prediction.json ../pair/later.json \
  --html ../pair/review.html --json > ../pair/result.json
```

Open the last report. **Frozen** marks zero timing shift. Inspect the coverage and timing error of each predicted cycle. The example supports both predictions. An offset peak could indicate an alias, waveform mismatch or genuine drift. Repeated inspection and subsequent tuning turn the visit into development data.

## Inputs, evidence and limits

Use the [periodic search specification](periodic.md), with optional `density_g_cm3`. A missing or null value uses 0.1–5 g/cm³ for grid guidance. Try explicit widths for uncertain, grazing or eccentric sources. A density estimate changes grid spacing but cannot eliminate a requested width. Widths at least a quarter of a trial period are excluded. Keep usable exposures shorter than three quarters of the minimum period. Depth bounds travel with the search for context. Fitted depths are unconstrained and this command makes no sensitive-null claim.

The separate later file has exactly one key, `sources`, containing one new visit in the same format. Its path resolves relative to that file. Use the same target, flux column and unit. The visit must start after all training exposures, within 100,000 days of the training origin, with a span of at most 5,000 minimum periods. A visit with no usable measurements cannot support a prediction.

The `templates/1` JSON includes source and specification fingerprints, training rows, search screens, refined candidates, any second-signal tests, per-sample fitted profiles, residuals, prediction and later evidence. Training epochs are days relative to `origin`. Positive internal loss and residuals denote dimming. The plots show the corresponding flux deviations. Completed searches exit 0, including insufficient support. Processing errors exit 2 and include a reason in JSON mode. Existing HTML and prediction files are protected against replacement.

## How the search works

- **Shape bank.** Inspired by [transit least squares](https://arxiv.org/abs/1901.02015), two straight stellar chords use impact parameters 0.25 and 0.9, a radius ratio of 0.08 and quadratic darkening coefficients 0.4 and 0.2. The disk integral uses 96 quadrature nodes over nested uniform stellar disks, each intersected with the finite planet. The loss is normalized to unit central-time amplitude for each chord. A cumulative integral over 4,097 samples averages the profile over each [exposure](https://arxiv.org/abs/1004.3741). The duration and depth are search parameters. These approximations cannot determine physical radii.
- **Search and comparison.** At each drift-limited period we accumulate inverse-variance weights and weighted loss into the nearest phase cells, at least 24 cells per shortest width. Circular FFT correlations profile the depth with a free constant per visit. The box uses the midpoint convention. Both families search the full permitted grid. The cost limit is 16,384 cells per period and 120 million cell evaluations per scan across shapes, widths and visits. The method skips periods without an admissible width. Up to five separated maxima per family get local period and epoch refinement using the original timestamps. Require four samples inside, four outside and two sampled cycles. The score is depth divided by its conditional standard error. Phase rounding, discrete widths and shortlist selection can miss signals. Separate visit maxima are screening diagnostics and can reflect only one event.
- **Stellar alternatives.** Compare a transit with a sinusoid and its first harmonic at half, equal and double periods, with sinc attenuation for each integration. Positive ΔBIC favours the transit. Four harmonic coefficients compete with one depth at fixed clocks. Any difference at or below six leaves a competitive alternative. The penalty omits the trial count and cannot give planet probabilities. Inspect the scatter and short-lag flags from the [periodic workflow](periodic.md). Here scatter is evaluated after fitting.
- **Additional clock.** After a crossing without a competitive Fourier alternative, search the primary residual across the same domain. Refine both timings and jointly profile their depths on the original rows. Compare residual candidates in order. Require both conditional scores to cross the cut. Exclude simple integer ratios through four or their reciprocals within a duration of accumulated drift. Omit primary contacts with a margin of one sixth of a duration on each side, allowing for exposure width. Require at least two represented cycles and a score of at least the greater of 3 and 60% of the cut outside that guard. Challenge the second signal with harmonics too. These checks reduce [subtraction artifacts](https://arxiv.org/abs/1703.09229) but may hide a genuine resonant pair. Depths add linearly. Mutual occultations, further signals and dynamical interactions remain outside this model.

## What counts as a prediction

A leading score of at least three and three sampled cycles allow an exploratory `linear-prediction/1` file, including below-threshold or ambiguous cases. Preserve the training status. The reveal replays the training inputs and requires an exact saved record before reading the new visit. Use the same installation because numerical differences can invalidate replay. This checks consistency and cannot prove the analyst had no earlier access to the data.

At each cycle k, propagate the fitted epoch and period covariance as Var(epoch) + 2k Cov(epoch, period) + k² Var(period). The local covariance includes depth and visit levels with the shape fixed. It can underestimate [prediction uncertainty](https://arxiv.org/abs/1503.05368) under correlated noise, alternate cycle counts or changing periods.

The reported improvement is χ² without the predicted dip minus χ² with it, fitting only the visit level. The joint value uses all predictions. Individual tests hold any companion fixed. The subsequent offset scan covers ±1 duration in 41 steps and leaves the prediction untouched.

A positive improvement of at least nine and a depth score of at least three support the prediction. A loss of nine or more disfavours it. A timing mismatch requires a shifted improvement of at least nine over both the flat alternative and frozen model, and displacement exceeding three timing errors and reaching at least 15% of the duration. Withhold a timing judgement if uncertainty is unavailable, three errors exceed half a duration, or a strong shift is inside the three-error range. Missing coverage and inconclusive outcomes remain explicit. These rules are development diagnostics. Calibrate them on independent stars before interpreting a population.
