# Where did the light disappear?

Use `missing-light localize` to ask where an eclipse occurred in a crowded TESS stamp. Keep the measured aperture depth fixed while changing the proposed host. The event, a periodic signal and a resolved ground light curve can point to different stars. The result is a set of conditional comparisons. It cannot validate a planet or assign odds to the hosts.

## Try a known scene

From the checkout with the [locked environment](../README.md) active, choose a new directory.

```sh
python examples/localization.py field
missing-light localize field/localize.json --html field/blend.html --json > field/result.json
missing-light localize field/periodic.json --html field/variable.html
missing-light localize field/missing.json --html field/missing.html
missing-light localize field/unresolved.json --html field/unresolved.html
missing-light localize field/moving.json --html field/moving.html
```

1. Open `blend.html` offline. The simulation removes 63% of the light from Companion at column 5.85, row 4.18. Only about 1% of the pipeline aperture disappears. Switch from Target to Companion and compare the direction of the centre shift, inferred radius and required loss. Faint would have to lose more light than it provides.
2. Inspect the signed loss and the fit residual. Tap a cell or use the column and row controls. The same star remains selected across images. Check the numerical values before comparing colours because each image has its own range. Crossed cells are missing. A dashed square indicates the sampled pixel.
3. In the ground section, compare the predicted event window with the points and their errors. Companion has a deep eclipse. Target is quiet and Faint lacks in-event samples. The strip counts observations over a full orbit in 40 bins, with phase zero in the middle. A bin can include points outside the event.
4. Open `variable.html`. Switch between Missing light, Fundamental and First harmonic. The larger sinusoid belongs to Target. The eclipse still overlaps Companion. The light centre and geometry below the position always refer to the eclipse.
5. In `missing.html` the same eclipse falls outside all catalogue envelopes. In `unresolved.html` two catalogue entries coincide, so individual extractions are withheld. In `moving.html` a possible crossing prevents a stationary identification.

The HTML embeds private coordinates, survey labels and measurements. Use a fresh output path. Keep the original inputs with the report. JSON uses `localize/1` and includes input hashes, the scene, the aperture measurements, spatial fit diagnostics, curve samples and tested ground geometries. A nonzero exit signals a command or input failure. A successful study can legitimately return insufficient evidence.

## Prepare another observation

Start with a [pixel study](pixels.md) of one isolated event, including its scene, original TESS files, full BJD TDB midpoint and first-to-fourth contact duration in hours. Use a cutout up to 24 × 24 pixels. The local paths inside each file resolve from that file's directory. Supply the following separate JSON, replacing all example assumptions.

```json
{
  "study": "field.json",
  "period_days": 2.2,
  "epoch_error_min": 0.2,
  "period_error_s": 0.04,
  "correlation": 0,
  "duration_error_min": 1,
  "impact": 0.1,
  "variability_hours": null,
  "hosts": [
    {
      "id": "Target",
      "radius_solar": 1.0,
      "radius_error": 0.03,
      "density_kg_m3": 1400,
      "density_error": 130
    }
  ],
  "ground": []
}
```

Use an orbital period of at least five durations, a fixed impact parameter between zero and one, and absolute one-standard-deviation errors in the indicated units. Correlation refers to the epoch and period at this midpoint. Zero asserts a fixed value. Set `variability_hours` to a known positive period for the optional sinusoid comparison. Use empty arrays for unavailable stellar properties or surveys. Each supplied host must match one scene ID. The seed for the aperture and geometry draws defaults to 2016 and can be changed with `--seed`.

### Resolved ground observations

Prepare quality-screened, consistently normalized relative photometry. Retain the original archive query, timestamps, observatory, barycentric correction and filter calibration separately. Correct to **full BJD TDB at mid-exposure** before use. Never relabel UTC, HJD or a reduced Julian date. The program trusts the clock you declare. Inspect field motion and blends at the original observations and register the supplied coordinates to the epoch of the pixel study. If a source was unresolved at the ground epoch, omit that series or use a conservative effective resolution.

One entry in `ground` has the following shape. This intentionally short series lacks adequate coverage. The example generator writes complete series.

```json
{
  "id": "Target",
  "source": "Simulation",
  "captured": "2025-01-01",
  "band": "r",
  "scale": 1.0,
  "scale_error": 0.02,
  "ra": 0.004,
  "dec": 18,
  "resolution_arcsec": 1.5,
  "clock": "BJD_TDB",
  "samples": [["2459000.00000000", 1.001, 0.006, 45]]
}
```

Each row holds decimal midpoint text, relative flux, positive flux uncertainty and exposure seconds. Use strictly increasing times within 100 years, decimal degrees for sky coordinates and a retrieval date for `captured`. Each star, source and passband combination must be unique. Supply up to 48 series and 40,000 rows total within the 8 MiB JSON limit. Scale multiplies the required TESS fractional loss on that star to predict the resolved band depth. Set both scale fields to null when the passbands cannot be related. The command performs no archive requests.

## How to read the evidence

### Detector fit

Use the same supported cadences as the aperture study. Times within half a duration are event samples. Controls start at 0.75 duration from the midpoint. Keep pixels with complete positive error support across both windows. Require both shoulders, the entire pipeline aperture and at least 12 usable pixels. Predict the control field at each event pointing with a level and slope plus supported linear and quadratic pointing terms. Subtract the measured event from that prediction. The noise scale includes prediction leverage, a measurement floor, event scatter and a bounded lag-one control correction. A shared trend, cosmic ray or contaminating event can still bias the result.

At each trial location, fit a pixel-integrated Gaussian with positive loss and a free sky plane by weighted least squares. Refine a half-pixel grid to 0.004 pixel. Coordinates use zero-based centres at reference pointing. The event image itself includes the mean event shift. The nominal radial envelope combines the largest curvature axis at Δχ² 5.991, residual scale, registration, the maximum displacement under a width perturbation and a small grid allowance. Add 2.45 catalogue position errors when checking overlap. The radius is a sensitivity diagnostic without calibrated coverage. It can miss secondary peaks and systematic errors in the response or WCS.

Use `status` before reading a layer's trial `position`. The display withholds an interpretation for weak improvement (scaled square root below 6), edge truncation, unstable curvature or radius above one pixel, inadequate pointing, residual variance factor above 9, moving features or an unsupported requested frequency. These are screening choices. `free_gain` compares the best free location against the least discrepant catalogue fit. An unmatched location can also indicate a bad response model. Even a precise overlap leaves an unresolved companion possible.

For a supplied period, fit sine and cosine at the fundamental and twice its frequency on controls only. Require at least two cycles, four cadences per fundamental, adequate samples and a well-conditioned design. Profile both coefficients at one position. Amplitude is positive by construction and biased at low signal. Aliases, correlated coefficients and multiple variable stars can confound the comparison. This is a known-frequency test.

### Competing hosts

* Light centre. For aperture centre C, candidate response centre H, lost flux L and remaining flux F, the predicted displacement is (C − H)L/F. Compare the observed vector with propagated pixel errors and perturbations to registration, width and catalogue location. Multiple predictions can lie inside the same approximate two-dimensional envelope.
* Joint flux. Fit all moving templates and a background plane at each cadence, retaining signed estimates. Reject a normalized design condition number above 25 or a poorly supported source. A large scene can exceed the local work bound. The response matrix measures errors under separate width and registration shifts at representative pointing. Entry i,j describes the fraction of source j that can leak into estimate i. A bright neighbour can dominate even at low leakage. Depth compares the mean event flux with the median control flux. A median reduced χ² above 9 suppresses this depth and retains diagnostic curves.
* Geometry. Approximate each aperture loss distribution with separate lower and upper Gaussian scales from its central 95% range. Draw duration, radius and density independently using shared quantiles across hosts. For a uniform disc with a dark, fully transiting companion of negligible mass, k is the square root of the required loss. At fixed impact b, period P and duration T, (a/R)² = b² + ((1+k)² − b²)/sin²(πT/P). Circular density is 3π(a/R)³/(GP²) in SI. Compare with the supplied density. Keep the feasible count out of 2,048 and require at least 128 for ranges. The period is fixed here. Eccentricity, grazing geometry, luminous companions and limb darkening can change these estimates. Density tension alone cannot reject a host.

### Ground comparison

Require an offset within half the resolution, separation from other catalogue stars beyond that resolution and known motion for a displaced epoch. Fold on the supplied clock, propagating epoch and period covariance across signed cycle counts. Require three samples in the expected window and on each shoulder, timing error at most a quarter duration and exposures no longer than half a duration locally.

Within 2.5 durations, fit a floating baseline and an exposure-integrated box at 31 offsets and five widths from half to 1.5 times the duration. Keep all supported fits. Compare the best positive gain with flat flux. Allow extra scatter in the errors and check for tied sampling solutions. Require loss divided by error of at least five, timing agreement within 0.1 duration plus twice the timing error, width agreement within 0.26 duration plus twice the duration error, and depth agreement within three combined errors. The discrete box can prefer a shorter duration than a limb-darkened transit. A compatible dip supports further study. Survey systematics, timing variations, colour assumptions and the number of trials preclude interpreting this as a detection probability.

### Further reading

[Kepler difference imaging](https://arxiv.org/abs/1803.04526), [TESS Localize](https://arxiv.org/abs/2204.06020), [TGLC](https://archive.stsci.edu/hlsp/tglc) and [DEATHSTAR](https://arxiv.org/abs/2312.08373) motivate the comparisons. This local model uses its own response approximation and screening thresholds.
