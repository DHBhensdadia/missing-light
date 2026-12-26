# When does a transit change?

Try a different clock, remove suspect events and check whether the apparent trend survives. For a pair of signals, test predictions from interacting planets on later transits. For an eclipsing binary, look for multiple dips as each star crosses the planet's path.

## Reproduce two experiments

From a [configured checkout](../README.md), choose a fresh private directory.

```sh
work=../transit-study
uv run --locked python examples/dynamics_trial.py "$work"
for case in timing binary
do
  uv run --locked missing-light dynamics "$work/$case.json" "$work/$case" --json
done
```

Open each **report.html** locally. Tap a mark or use the slider and arrow keys for exact readings. Reset clears the selections and keeps your display preference. Keep **result.json**, the original tables and the studies together. The receipt gives the SHA-256 of the result. Reports include input values and file names. Treat them as private.

- **Timing** shows the two signals on one time axis. Compare Original with Adjusted, then Clean. The planted clock error and anomalous events obscure an anticorrelation. The first two settings include flagged events.
- **Changes** compares first-to-last contact duration and depth. Inspect the trend under both choices and its sensitivity to removing one event. The simulated durations grow by four minutes per year. The two apertures collect different fractions of the host's light.
- **Interactions** orders solutions by earlier fit. The circular pair predicts the later events much better than the linear clocks. A nearby family with different masses and small eccentricities predicts them about as well. Open marks show later measurements. **Measurements** includes unsupported events and, for measured windows, individual cadences.
- **Passages** in the binary report shows dips from both stars at different offsets. The moving model should find all five revolutions at 19.3 days and an offset of three days. **Grid** compares scores and support. **Eclipses** reveals a strong spurious 18-day solution when eclipses are retained.

The [generator](../examples/dynamics_trial.py) integrates the star and planets in an inertial Cartesian frame with fourth-order Runge–Kutta. It samples a uniform occultor at 1,500 points and 31 instants per exposure for the binary and adds smooth stellar eclipses. These are injection checks under specified noise.

## Input conventions

Edit copies of the generated JSON. Both formats require a `target`, `kind` of `simulation` or `observation` and `clock` of `BJD_TDB`. Supply full barycentric mid-exposure dates **as decimal strings**. Verify the time standard and reference yourself before use. Other numerical fields are JSON numbers. Tables use the [prepared observation format](../src/missing_light/evidence.py) with TDB day offsets, matching target and paths relative to the study. Missing flux, missing times, nonzero quality and masked cadence IDs are excluded. Do not reuse exposures or reclassify synthetic tables.

### Timing series

In `variations/1`, set a common `train_through` date before seeing later values. Give one to eight signals in `planets`, each with a unique `name`, nominal `epoch`, `period_days` and up to 512 events. At most 2,048 events total. Each event has a unique source identifier, a nonnegative integer cycle within the signal, and a setting identifying band, aperture and relevant instrument configuration. Positive `correction_min` adds minutes. `clock_sigma_min` enters every fit in quadrature. Flag suspected spot crossings with `spot`. Give the host flux fraction `share` and its standard uncertainty `share_sigma`.

Use either a `measurement` containing `bjd_tdb`, `sigma_min`, `duration` and `depth`, or a `window`. Duration in minutes and measured aperture depth in ppm are each a pair of value and standard error, or null. Supply measurements that already account for integration time. A complete window event looks like this.

```json
{
  "cycle": 0,
  "source": "sector A visit 1",
  "setting": "red, wide, 120 s",
  "correction_min": 0,
  "clock_sigma_min": 0.03,
  "spot": false,
  "share": 0.91,
  "share_sigma": 0.02,
  "window": {
    "selection": {"table": "visit.json", "mask": [], "limits_min": [-240, 240]},
    "duration_min": 145,
    "exposure_s": 120,
    "noise_ppm": 320
  }
}
```

Select up to 3,000 cadences within one day and less than half a period on each side of nominal transit. The local trapezoid fits a baseline and slope, depth, centre, total duration and flat fraction with exact exposure averaging. Inspect covariance in centre, duration, depth order. Lack of baseline, unresolved contacts, weak or ambiguous timings can withhold an event. A strong positive residual or poor fit flags it for sensitivity testing. A spot flag does not identify the cause.

Earlier centres (nominal date through the cutoff inclusive) determine the weighted affine clock at the mean earlier cycle. At least three are required. Later χ² uses the full forecast covariance, measurement variance plus the projected two-parameter clock covariance. Pairs use nearby nominal times within half the shorter period without reuse. Their correlation is descriptive. Depth and duration trends use **all** dates. The controlled slope excludes flags and allows separate setting offsets. Corrected depth divides by host share with first-order independent error propagation. The persistence check requires three standard errors and the same sign under every single deletion. Shared errors, stellar activity and unmodelled colour dependence can still mimic a trend.

### Two interacting planets

Set `dynamics` to null to skip. Otherwise order signals inner then outer, with the first outer epoch within one outer period of the inner epoch. Require six earlier and two later clean timings each. Set `star_sun` and 2–24 distinct named `families`, each with two ordered `elements` giving `mass_earth`, eccentricity `e` (0–0.35) and periastron argument `omega_deg` (zero for circular). The period ratio must exceed 1.05 and be at most eight. Keep within 600 inner periods and 2,800 periods summed over families.

The planar, edge-on model initializes astrocentric osculating elements 0.16 inner periods before the first inner epoch. Nominal epochs specify Keplerian inferior conjunctions. The +y direction faces the observer, with increasing x at conjunction. A symmetric fourth-order integration includes stellar recoil. Hermite interpolation locates conjunctions. Two resolutions test timing agreement to 0.08 min. Reject excessive sampled energy drift, close approaches, lost crossings and ambiguous cycles. Each discrete family fits an affine timing correction per planet using earlier data only. Corrections profile epoch and period offsets without reintegrating. The Δχ² ≤ 9 list is a comparison aid. A finite grid and a short integration cannot establish a posterior, unique masses or stability.

### Moving stars

For `binary/1`, provide one `table` and `mask`. The epoch is the stellar conjunction with the secondary in front. Specify the binary period, both masses and radii in solar units, primary share of total light, trial planet radius in solar units, exposure in seconds, white scatter in ppm and additional eclipse margin in minutes. Test up to 160 combinations of `periods_days` (at least four times the binary period) and `offsets_days` from epoch to foreground barycentric conjunction, within the shortest trial period. Limit coverage to 256 trial periods.

Assume prograde circular edge-on motion, a detached binary, a massless Keplerian planet and uniform stellar disks. Integrate each projected overlap at nine sub-exposure midpoints. The template can include multiple dips per revolution. The stationary comparison places the primary at the barycentre. Both mask stellar eclipses through contact plus half an exposure and the extra margin. **Unmasked** deliberately violates this protection to show contamination.

Within each conjunction window project a local level and slope out of the data and template. At least three exposures must sample loss with three quiet samples on either side and ten total. Scores use the fitted common loss scale divided by its white-noise error. Require a combined score of seven and at least three independent revolutions scoring three or more each. Passing trials rank first. The full grid and leading passages for each model are retained. Thresholds are exploratory. They do not correct for searching many periods, red noise, ephemeris drift, grazing geometry or dynamical instability. Check eclipse residuals and run controls on the actual sampling before follow-up.

## Further reading

[Transit timing measurements](https://arxiv.org/abs/1606.01744) · [Spot biases](https://arxiv.org/abs/1306.0739) · [Exposure integration](https://arxiv.org/abs/1004.3741) · [Mass and eccentricity ambiguity](https://arxiv.org/abs/1207.4192) · [Numerical timing models](https://arxiv.org/abs/1403.1895) · [Circumbinary search](https://arxiv.org/abs/1909.07443)
