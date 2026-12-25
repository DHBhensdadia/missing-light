# Find individual dips without a period

Use this experiment when a light curve might contain one transit or irregularly spaced dimmings. It scans elapsed time directly. An alert means a window deserves inspection. Stellar variability, detector steps and eclipsing binaries can all produce alerts.

**The uncertainty target was missed on independent simulations.** Treat the estimates as starting points for follow-up. There is no validated 90% coverage claim for new stars.

## Run a complete local trial

Use fresh output names after installing the locked environment. The example and the CPU training command need no network or GPU. Training uses its own simulator. The disk example uses separate code and seeds.

```sh
uv run --locked python examples/event_trial.py trial
uv run --locked missing-light events fit --save detector.json --seed 2701
uv run --locked missing-light events find detector.json trial/visits.json --save search.json --html dips.html --refit
uv run --locked missing-light events audit search.json trial/visits.truth.json --json
```

1. Open `dips.html` locally. Select a proposed interval on either track, or use the chronological menu. The initial selection is the highest scoring sequence event. Switching methods selects the nearest available centre. Check its date before comparing. The scores use different units.
2. Compare the two dips on either side of the gap. Hatching shows adjacent midpoints separated by more than the larger of 15 minutes and four median time steps. Marks retain their position in elapsed time. Short proposals have a minimum visible width. Read exact widths in the detail view. The exposure slider or a tap on the plot gives JD TDB, flux relative to unity in parts per million and integration length.
3. Inspect **Joint samples** when estimates are supported. Each draw carries a correlated timing offset, duration and depth. Escape restores focus. Try Paper and Mono. Motion follows system preferences. Reset returns to the initial proposal.
4. Check the projected disk comparison, including alternate grazing geometry. The example has two known injections and both detectors should find both. Try `trial/quiet.json` with new output paths for a null observation.
5. Save predictions before opening answers. Audit checks that predictions and reference refer to the same observation. To run elsewhere, take the locked checkout and train on the second machine. Copy only the saved model back for local use. JSON checksums detect accidental damage. Use trusted artifacts. Generated files and reports embed the observation and can contain private information.

## Observation contract

Use a UTF-8 JSON object with exactly the following fields. Each input and saved JSON document is limited to 8 MiB.

| Field | Meaning |
|---|---|
| `id`, `target`, `source` | Printable observation identifier, star and provenance, up to 128 characters each |
| `time` | 24 to 40,000 strictly increasing exposure midpoints in absolute JD TDB over at most 400 days |
| `flux` | Relative flux aligned to time, median within 0.05 of unity and individual values between 0.5 and 1.5 |
| `seconds` | Integration duration, either one number or an aligned vector, 1–3,600 seconds |

Normalize one instrument and passband consistently. Remove flagged samples and retain holes. Supply actual integration lengths where available. Keep period, epoch, expected duration and all answers out of the input. The detector rejects extra fields. A scalar difference-based noise scale cannot capture every systematic or heteroscedastic error.

An audit reference has four fields. Use the observation `id`, the SHA-256 of its exact input bytes as `sample`, a descriptive `kind` and `events`. Give up to 512 disjoint events in chronological order. Each entry contains `center` in absolute JD TDB within the observation span, `hours` from first to fourth contact, and `depth_ppm` for the unsmeared maximum loss or null when unknown. Use an empty array for a null. Catalogue times are projections subject to clock errors and timing variations. Include expected events in gaps and count their misses.

The audit pairs proposals and answers one-to-one in chronological order. It maximizes the match count then total intersection over union. A match requires at least 0.3 intersection over union and an absolute centre error no greater than half the reference duration. Indices refer to the original arrays, starting at zero. Positive minutes mean the proposal was late. `extra` counts unmatched alerts, including any real events missing from the answer key. Timing errors use matches only. Coverage uses supported matched estimates with a reference for that coordinate. Joint coverage requires all three. Report denominators alongside results.

## How the search works

- **Centre scoring.** Evaluate windows of 1, 1.5, 2.25, 3.375, 5.0625 and 7.59375 hours at actual samples. Form 18 elapsed-time bins over three widths. Six bins span the event. Each outer four-bin wing needs two samples and the event needs three. A linear wing contrast reduces local slopes. Empty bins have their own visibility channel. Noise is the median absolute deviation of successive short-step differences divided by 0.95387255, with a floor.
- **Two methods.** Sixteen shared tanh filters combine scaled time-bin contrasts and masks. A learned readout gives a logit for each centre and scale. The comparison uses the central box depth against the same wings, scaled for sample counts. Only profile estimation and disk checks integrate the model over individual exposures. The detector compares exposure midpoints. The architecture builds on [direct event detection](https://arxiv.org/abs/2108.00670) with one-dimensional time bins.
- **Training.** Separate random streams generate training, null, reference and calibration populations. Training includes trapezoids, steps, spikes and quiet series, including deliberately mistimed and wrong-width proposals. Each method uses the upper empirical 95th percentile of maxima from 100 quiet 36-hour series. These thresholds give no universal false-alarm guarantee. Keep the best width per centre, suppress overlapping local maxima by descending score and disclose truncation beyond 32 proposals per method.
- **Parameter distribution.** Fit exposure-integrated trapezoids with a locally profiled baseline. Describe the best fit by log duration, log depth, log signal strength, ingress fraction, log exposure ratio, largest relative gap and log residual scatter. Use 32 nearest recovered simulations in scaled summary space. Transfer their joint centre errors relative to duration and log ratios of true to fitted duration and depth. These empirical draws approximate local errors. They are not Bayesian posterior samples.
- **Calibration.** For supported matched recoveries on fresh simulations, take the maximum absolute standardized error across the three coordinates using neighbour medians and robust scales. Use order statistic `ceil(0.9 × (n + 1))` for the simultaneous region. Return [low, median, high] per coordinate. The intervals are separate from the distribution of raw draws. [Split conformal reasoning](https://arxiv.org/abs/2107.07511) depends on exchangeability. Selection, multiple candidates and a different simulator or noise distribution can invalidate extrapolation.
- **Physical checks.** Withhold rapid estimates when coverage, residuals, signal strength, profile limits or simulation support fail. Try the single-chord grid automatically. Use `--refit` to check all sequence proposals. Two baseline wings and 9–1,500 local samples are required. This comparison assumes constant projected speed, a spherical host, no dilution and quadratic limb coefficients 0.4 and 0.2. It integrates [blocked intensity](https://arxiv.org/abs/astro-ph/0210099) over each exposure and profiles a local slope and level. Inspect the best and opposite geometry and any boundary warning. The change in χ² is descriptive. Continue with [sparse timing](sparse.md) or, with a supported period, [physical fitting](physical.md) to test host and orbit assumptions.

## Independent challenge

Generate the extended trial by adding `--suite` to the example command using a fresh directory. Score each observation before opening its matching `.truth.json`. The generator averages 11 subexposures on a circular sky track and computes exact overlaps with 48 nested luminous disks. The default model used 340 supported reference examples and 131 calibration recoveries. A local trial produced the following counts.

| Series | Sequence matches | Box matches | Unmatched sequence / box alerts |
|---|---:|---:|---:|
| Ordinary isolated transits | 122 / 128 | 96 / 128 | 1 / 4 |
| Grazing, diluted, gapped and correlated cases | 3 / 48 | 3 / 48 | 7 / 0 |
| Quiet, spike and step controls | 0 expected | 0 expected | 1 / 20 |

On the 96 ordinary events matched by both methods, median absolute timing errors were 6.97 minutes for the sequence model and 4.46 minutes for the box. Of 122 ordinary detections, 112 received rapid estimates. Their median absolute timing error went from 7.77 to 4.06 minutes after refinement. The simultaneous intervals covered 92 of 112 (82.1%). Only three matched difficult events received estimates. These limits rule out relying on this trial as confirmation of survey performance or calibrated physical uncertainties.
