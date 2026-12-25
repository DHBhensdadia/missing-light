# How much light could each star supply?

Use `missing-light pixels` to examine one event in a local TESS target pixel file. The offline report puts the control image, the actual exposure and their difference on the same grid. A proposed host has to explain the measured light loss as the aperture changes. This is a screening test. It leaves the source of the event open.

## Try the controlled example

From the checkout with the [locked environment](../README.md) active, choose a fresh directory.

```sh
python examples/pixel_study.py stamp
missing-light pixels stamp/blend.json --html stamp/blend.html --json > stamp/result.json
missing-light pixels stamp/crossing.json --html stamp/crossing.html
```

1. Open **blend.html** and select **Companion**. The nominal aperture loses about 10,429 ppm. This star supplies about 1.66% of the aperture light, so a loss near 63% of its own flux could explain the change. Switch to **Wide** and **Exclude companion**. Depth moves from about 26,387 to 1,237 ppm. The comparison table transfers the same eclipse to every mask. Try the alternative **Target** prediction.
2. Select any cell or use Column and Row. Compare the location and flux in all three images. The fixed aperture and zero-based WCS coordinates stay put. The selected star has a dashed ring, the pipeline centroid a cross. The two intensity maps use one fixed asinh scale from zero, with negative values available numerically. The difference has a symmetric scale. Positive means missing light. A single-frame residual also contains image motion and noise.
3. Use the exposure slider, arrows or brightness trace, then **Event centre**. **Next gap** visits exclusions. The file includes a reported cadence with no pixel frame, a flagged exposure and a missing pixel that matters only to the wide mask. The comparison uses 142 common samples. The raw view preserves the individual sums. The default trace shows the fitted baseline removed and the mean event baseline added back.
4. In **crossing.html**, enable **Sky pixels** and step through **Next crossing**. The triangle follows a moving excess. Inspect contributions at the two edges and through the centre. A sky crossing could produce an apparent loss if it raises a background estimate. The example injects positive light only.

## Prepare a study

Copy the generated JSON to adapt it. Resolve local paths relative to the study file. Keep the case, observations and exported HTML or JSON together and private. Use an unused HTML path. No network request, catalogue query or resampling of the image grid occurs.

| Field | Meaning |
|---|---|
| `pixels` | Uncompressed TESS SPOC target pixel FITS with PIXELS and APERTURE. Use the calibrated FLUX and FLUX_ERR cube in electrons per second, FLUX_BKG and POS_CORR1/2. |
| `light` | Matching SPOC light curve with SAP_FLUX in electrons per second, or null. The test compares SAP before crowding correction. |
| `mid_jd`, `hours` | Full barycentric JD TDB as decimal text and duration in hours from 0.01 to 72. Include only one event in a study spanning five durations. |
| `masks` | Up to seven more apertures, each with a unique `name` and a nonempty `pixels` list of [column, row] pairs. Coordinates start at zero at the lower left. Pipeline uses bit value 2. |
| `sky` | Explicit pixel list for the sky diagnostic, [] for no sky test, or null for bit value 4. Check product semantics before using pipeline flags. |
| `scene` | Dated local TESS-band snapshot and model uncertainties. The first star is the intended target. Verify the identification and alignment yourself. Include possible contributors beyond the edge. |

For example, this scene describes a single source. The calibration and uncertainty values are illustrative. Replace them with estimates for your field.

```json
{
  "source": "Simulated T band",
  "captured": "2025-01-01",
  "sigma": 0.7,
  "width_error": 0.025,
  "alignment": 0.025,
  "zero_point": 20,
  "zero_error": 0.02,
  "background_error": 0.3,
  "stars": [
    {
      "id": "Target",
      "ra": 359.9976912266546,
      "dec": 18.0,
      "epoch": 2010.4106776180697,
      "pm_ra_cosdec": 2160.0,
      "pm_dec": 0.0,
      "mag": 9.896518287104437,
      "mag_error": 0.035,
      "error_px": 0.01
    }
  ]
}
```

Use ICRS degrees, Julian reference year and proper motions in milliarcseconds per year. The east component includes cos(dec). Supply both components or two nulls. The model uses constant tangent velocity, ignoring parallax and radial velocity, then the APERTURE tangent WCS. Inspect the distance to the brightest reference pixel within 1.8 pixels. It can belong to a neighbour. Missing motion retains the catalogue position with a warning.

Give each source its T magnitude, error and per-axis position uncertainty in pixels. Supply the magnitude corresponding to one electron per second as `zero_point`, with uncertainty `zero_error`. The Gaussian width `sigma`, its uncertainty `width_error` and common registration uncertainty `alignment` are in pixels. The common background uncertainty `background_error` is in electrons per second per pixel. Use one standard deviation for input errors.

## Reading the evidence

**Coverage.** Verify original FITS checksums for the primary and consumed extensions. An invalid checksum anywhere fails the study. The evidence preserves library disagreements. Match identities and cadence numbers. Reject conflicting times. An unavailable pixel exposure remains blank even if SAP is present. Untimed rows without a companion time cannot be placed and are counted separately. No substitute frame is chosen at the centre. Other exposures can still support a mean depth if they bracket the centre. A target outside the stamp leaves the aperture measurement available for inspection.

**Depth and pointing.** Require quality zero, finite flux and positive finite errors in all compared masks. Use at least three event samples within half a duration, with at least six controls per side from 0.75 through 2.5 durations. Fit a robust linear trend on the controls. With at least 20 controls, also test standardized engineering shifts and, when supported, median sky. Ignore constant predictors. Decline a pointing model if an event shift exceeds the control range by more than half a control standard deviation. Omit an unsupported sky term. Require a well-conditioned fit and over 10% lower median absolute prediction error across five contiguous control folds. The flux centroid never trains the correction. An independent centroid regression reports motion left after accounting for time and pointing. Treat its residual as extrapolation if the event falls outside the control range.

Measure one minus mean event flux divided by the mean predicted baseline at those times. Preserve the time-only result. The depth covariance uses linearized baseline and event weights with residual contributions in contiguous blocks of up to three samples. Use the positive part of the empirical excess above the overlapping-pixel noise covariance to retain a formal floor. Subtract twice the cross-covariance for a depth difference. This approximates robust-fit leverage and does not model long-timescale correlations or correction-selection uncertainty.

**Light budget.** Integrate a circular Gaussian over each actual pixel boundary at the mean available event shift, using zero shift if missing. Total source rate in electrons per second is `10 ** (0.4 * (zero_point - mag))`. Compare the summed prediction with the measured baseline, leaving the signed residual visible. Report the fraction captured from a star separately from its share of the aperture. A share above one signals model tension. With a measured flux deficit and a predicted stellar contribution in the same units, their ratio gives the required loss. A 95% interval crossing one keeps a full eclipse possible. Do not turn a neighbour, an excessive loss or an apparently consistent budget into a source attribution.

Use 512 joint Gaussian draws with `--seed` (default 2016). Share calibration, width (floored at 0.05 pixel), registration and background across masks. Draw each source position and magnitude once per realization and propagate the full depth covariance. Predicted changes assume the same stellar loss inferred through the pipeline mask. Width and position uncertainty cannot fully represent an asymmetric or saturated response. The intervals are conditional on the supplied scene, independent input errors and measurement model.

**Motion.** Track the strongest positive residual against the control median and the larger of pixel error and robust control scatter. Require a peak of at least seven scales, with another pixel in the surrounding 3 × 3 patch reaching three. Link excess-weighted positions separated by at most 1.6 pixels and 2.2 cadence intervals. Require five positions, at least two pixels of fitted travel and at most 0.45 pixel RMS from a straight path. Report overlap separately for each mask and the sky footprint. This is a local diagnostic. A faint, curved, very slow or simultaneous second trail can be missed. The command neither identifies an asteroid nor subtracts the pipeline background again.

**Limits and replay.** JSON format `pixels/1` preserves fingerprints, mask membership, WCS, row mapping, per-frame evidence, exclusions, correction tests, covariance and scene assumptions. Limits include 96 MiB per FITS file, 40,000 input rows, 1,600 window samples, 64 pixels per axis, 300,000 window pixel measurements and 24 sources. Use a smaller field or a shorter event study when necessary.

## Further reading

See the [TESS pixel tutorial](https://heasarc.gsfc.nasa.gov/docs/tess/Target-Pixel-File-Tutorial.html), [TESS crowding guide](https://heasarc.gsfc.nasa.gov/docs/tess/UnderstandingCrowdingv2.html), [TRICERATOPS](https://arxiv.org/abs/2002.00691), [host-star modelling](https://arxiv.org/abs/2310.15833), [EVEREST injection tests](https://arxiv.org/abs/1607.00524) and [minor planet contamination](https://arxiv.org/abs/2601.02637). These studies motivate the comparisons. The thresholds and control procedures here are specific to this tool.
