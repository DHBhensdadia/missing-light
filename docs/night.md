# Can I cover the whole transit?

Use an offline plan to compare a target at different sites under alternative orbital clocks. The plan answers three separate questions. How uncertain is the time? Which parts of the visit fit? What depth error could the nominal visit support?

## Try two sites

From a [configured checkout](../README.md), use a new private directory outside the repository. These are simulated visits on fixed dates. The sky is calculated for the supplied coordinates.

```sh
uv run --locked python examples/night_trial.py ../night-study
uv run --locked missing-light night ../night-study/plan.json --html ../night-study/visits.html
uv run --locked missing-light night ../night-study/plan.json --later ../night-study/later.json --json > ../night-study/result.json
```

Open `visits.html` locally. Keep inputs, results and reports private. The report contains target and site information. Generating an HTML file requires a fresh path. The optional JSON output includes the numeric tracks, boundaries, model inputs, provenance and exclusions. The original history stream stays in the plan.

1. **Night.** At West ridge the dip runs from about 04:20 to 05:10. You requested another 30 minutes. Select **Visit end** and inspect the late baseline. The slot ends at 05:25, leaving about 15 minutes uncovered. Expand **Exact intervals and limits** for both UTC and local dates.
2. **Compare visits.** Select Island on the same cycle. The entire uncertainty envelope fits. The next Island event loses part of the transit to the Sun. The schedules are aligned by predicted centre. Compare their dates separately.
3. **Timing.** Inspect the alternative cycle assignment. Its timing spread alone exceeds the duration. To see the simulated later measurements in the report, include `--later ../night-study/later.json` when creating a fresh HTML file. Their observed minus predicted values are computed after the forecasts.
4. **Precision.** On the first visit the brightest comparison exceeds the linear range. The two remaining stars support a differential estimate. The simulated history suggests a larger depth error than the independent model.
5. Select the altitude trace or use the preview slider with arrow keys. The selected minute persists per visit while you check other panels. Use **Still sky** or **Mono** for a quieter view. Reset returns to the first visit and its centre.

## Supply a target and a clock

Adapt the [example generator](../examples/night_trial.py) or edit its JSON output. Each plan uses `format` = `night/1`, a `target` name, `kind` of `simulation` or `observation`, and decimal ICRS `ra` and `dec` in degrees. Supply a position appropriate to the observing epoch. The planner holds it fixed. Provide a positive expected `depth_ppm` in the measured band and nonnegative `before_min` and `after_min` for elapsed time at the telescope. Only use `clock` = `BJD_TDB` after confirming both the time scale and the barycentric correction. JD TDB on its own does not establish the latter.

Each item of `models` needs a distinct `name`, an increasing list of integer `cycles` and one `solution`. Pick distinct models for rival aliases. The cycle numbers refer to each model's own assignment. Include a single mode per model so the interval between two solutions cannot be mistaken for a plausible visit.

### Supplied ephemeris

```json
{
  "name": "Reference period",
  "cycles": [0, 1, 2],
  "solution": {
    "epoch": "2461056.993080055",
    "pivot": 0,
    "period_days": 3.17,
    "covariance_days2": [[0.000004, -0.000002], [-0.000002, 0.000009]],
    "duration_min": 50,
    "duration_error_min": 1.2
  }
}
```

Supply the full barycentric epoch as decimal text at the pivot cycle. The rows and columns of the covariance matrix follow epoch, period in that order. Use days squared throughout. For cycle offset n, the linear model has centre T + nP and variance C₀₀ + 2nC₀₁ + n²C₁₁. The first-to-last contact duration has an independent Gaussian error. Use samples for correlated or strongly asymmetric durations.

**Joint draws.** Replace the solution with `pivot` and `draws`. Each of 80 to 20,000 equally weighted rows contains [epoch text, period in days, period increment per cycle in days, total duration in minutes]. For each row the centre is T + nP + n(n−1)ΔP/2. The displayed nominal event uses the median centre and median duration. Contact bounds retain each draw's timing and duration together.

**Verified case.** For a [folio](folio.md), match the target and kind exactly. Replace the solution with `{"contact":0,"duration_min":158,"duration_error_min":5}`, substituting a justified duration and error. Add `--case CASE_DIRECTORY --expect MANIFEST_SHA256` to the command. The planner verifies the latest case and its ancestry, then uses the measured pivot, period and covariance. Zero selects the primary clock. Positive indices select alternatives in stored order starting at one. The supplied depth and duration represent the planned observation. Check the fit, identity, coordinates and flux dilution before using them. Clocks with timing tension or an ambiguous forecast are refused. A two-centre fit carries a warning.

### Read the uncertainty

The middle 95% of predicted centres defines the timing span. Contact bounds use 1.25% and 98.75% quantiles. The envelope extends from the earlier of the nominal or lower ingress to the later of the nominal or upper egress, plus both baselines. The wider contact bounds allow for the two edges. These are conditional intervals under the chosen model. Changes in the clock, unmodelled timing variations and sparse samples can defeat them.

Timing is marked stale when its span reaches the nominal duration. Each site also checks its time budget and the longest continuous usable interval in the preview. Actual coverage additionally tests the location and length of the entire visit. For a Gaussian clock the **Timing** panel finds the first cycle at or after the selected one where the centre span reaches each fixed threshold, searching through cycle 1,000,000. It tests the supplied duration and the site's maximum minutes. With joint draws, inspect the requested cycles individually. Overlapping centre predictions or an envelope longer than a day withhold a single-night preview.

A separate `--later` file is an array of measurements with `model`, `cycle`, `bjd_tdb` as decimal text and `sigma_min`. Freeze the plan before examining those measurements. The interval flag checks the measured centre against the original prediction. The standardized residual combines measurement and prediction standard deviations assuming independence. The observations do not refit the clock.

## Sites and visibility

| Site field | Meaning |
|---|---|
| `name`, `lon`, `lat`, `height_m` | Distinct name, east-positive longitude and latitude in degrees, WGS84 elevation in metres |
| `zone` | IANA name such as `America/Phoenix`. Local timestamps include their offset even when the hour repeats. |
| `alt_min`, `sun_max`, `moon_min` | Target altitude floor (at least 10°), solar altitude ceiling and minimum lunar separation in degrees. The Moon constraint applies above the geometric horizon. |
| `max_visit_min` | Maximum continuous time budget for one visit |
| `slots` | Sorted, disjoint pairs of UTC limits such as `[["2026-01-16T09:00Z","2026-01-16T12:25Z"]]`. Empty means no calendar restriction. |
| `instrument` | Camera model below, or `null` to evaluate geometry alone |

The planner solves for the observer's arrival time by iterating the [Astropy barycentric light travel time](https://docs.astropy.org/en/stable/time/index.html) separately at each contact and bound. It converts the result to UTC and the named site zone. Baseline lengths are elapsed site minutes. The report uses built-in solar system positions, packaged IANA rules and [bundled Earth orientation](https://docs.astropy.org/en/stable/utils/iers.html) with downloads disabled. It flags predicted orientation. A two-day guard at the table edges and an unsupported leap-second night can suppress the preview. Update the installation and recheck local time rules before relying on future dates.

The chart extends about an hour beyond each side of the envelope. It shows the altitude above the horizon. The wider central stroke marks the transit between baselines. Thick marks in the envelope track denote uncertain contacts. Access combines the sky limits and supplied slots. The one-minute sky samples use linear interpolation at crossings. Very short excursions and grazing limits need finer verification. Check local terrain, weather, pointing, refraction, lunar sky brightness and actual availability with the observatory. No commands are sent to a telescope.

## Instrument and comparison history

Supply the following fields together. Keep the exposure and residual history specific to one observing setup.

| Fields | Interpretation |
|---|---|
| `band`, `diameter_m`, `zero_e_s_m2` | Passband, aperture diameter, measured electrons per second per square metre at zenith for magnitude zero. Include throughput and aperture losses once. |
| `mag`, `comparisons`, `extinction` | Target magnitude, array of comparison magnitudes in the same band and magnitudes per additional airmass |
| `exposure_s`, `overhead_s`, `ramp_fraction` | Integration and dead time in seconds. Fraction of the total duration in each linear edge, from 0 for a box through 0.5 for a triangle. |
| `pixels`, `sky_pixels`, `peak_fraction`, `linear_e` | Photometry and sky pixel counts, fraction of collected star electrons in the brightest pixel and linear ceiling in electrons per pixel |
| `sky_e_s_pix`, `dark_e_s_pix`, `read_e` | Sky and dark rates per pixel, then read noise in electrons RMS per pixel |
| `scintillation_factor` | Site coefficient in the [modified Young approximation](https://arxiv.org/abs/1506.06921). The example uses 1.5. Check the long-exposure assumptions at your site. |
| `history` | Either `null` or an object with `source`, `cadence_s` and an ordered `residual_ppm` array. Use comparable off-event differential data and preserve missing slots with `null`. |

Only complete integrations on a fixed cadence from the nominal visit start enter the fit. The noise model uses secant airmass, Poisson counts, sky-estimation noise, dark current, read noise and approximate scintillation. The estimator divides by the summed comparison flux and assumes independent stars. A comparison exceeding the linear limit is removed throughout. A nonlinear target, missing comparison ensemble, fewer than three complete samples in any of the before, inside or after regions, or an unstable fit withholds the estimate.

The model fits an exposure-averaged unit profile with a constant and slope. It projects those same weights through nonoverlapping, cadence-matched residual blocks, preserving the observing gaps. At least four valid blocks are needed. The larger of the independent error and historical RMS becomes the planning uncertainty. This avoids counting the white component twice. A few blocks are weak evidence. The depth-to-error ratio is conditional on the nominal time, shape, passband and comparison stability. It cannot guarantee detection.

Work is bounded to one target, up to eight sites and 32 site–event pairs per command. Split larger studies and preserve their inputs and receipts.
