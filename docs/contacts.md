# Measuring transit times, shape and depth

Start with a [prepared observing series](periodic.md), a trial midpoint in absolute JD TDB, a trial period in days and a first-to-last duration estimate in hours. Preserve the actual exposure lengths, uncertainties, masks and quality flags. A search such as [sparse](sparse.md) can supply a hypothesis. Record whether you chose it by inspecting or searching these same observations.

## Try a known signal

Use a new private directory outside the checkout. HTML reports work offline and embed the original usable rows. Keep JSON and HTML with the observation.

```sh
uv run --offline --no-sync python examples/contact_trial.py ../contacts
uv run --offline --no-sync missing-light measure ../contacts/train.json \
  --clock 2457001 2.004 2.633 --origin fixed --host-fraction 0.80 0.01 \
  --html ../contacts/measurement.html --json > ../contacts/result.json
uv run --offline --no-sync missing-light measure ../contacts/skew.json \
  --clock 2457001 2.004 3 --origin fixed --html ../contacts/slopes.html
```

The five simulated aperture visits have 2–10 minute exposures. Expect a pooled depth near 14,619 ppm. A host contributing 80% of the light would need to dim by about 18,273 ppm to explain it. The fourth visit also contains a flare.

1. Open **Largest residual**. It selects a measurement in cycle 3, about 9.6 standard errors above the fitted transit. Choose **Transit + flare** to see how much of the residual remains on the same exposure. Use the plot, exposure slider or ranked selector to inspect the original times.
2. Open **Contact times** for the measured edges and their errors. The pale dashed trace is the instantaneous trapezoid and the solid trace joins selected model averages. Horizontal sample marks span the exposures. Do not infer measurements between them. The residual scale adapts to the selected fit.
3. Open **Depth & influence** to inspect each visit's weight and the change when that visit is omitted. **Compare symmetry** repeats the fit at the supplied and fitted midpoint, and with midpoint sampling. In the skew example the trailing edge lasts about 42 minutes longer than the leading edge.
4. Compare the **cycle count** assignments. Choose a timing residual and inspect the corresponding visit. Return to restore the previous exposure and model. Check any additional predicted crossings with the [gap and sensitivity tests](sparse.md).
5. For two more single-event examples use `long.json` with `--clock 2457001 2.004 3.752` or `triangle.json` with `--clock 2457001 2.004 3`. The triangular model has an apex and no distinct inner contacts. Neither example alone can determine a period.

## What the command assumes

- Use `--origin fixed` for a preselected trial clock or `--origin searched` for a clock selected using the data. The default is `unknown`. This records provenance. Mid-times and the linear ephemeris are refitted in all cases. The S/N is conditional and has no correction for searching many periods or choosing the best measurements.
- The trial clock defines which observations to examine. The specification's period limits bound the alternate cycle enumeration. Other periodic search settings remain in the fingerprinted specification and do not impose a shape prior or a search threshold here. Use 0.05–1,000 days, 0.01–240 hours, period longer than four durations and at most 128 trial cycles within the covered interval. Use at most 16 visits and 40,000 rows.
- The default `--flux-state auto` recognizes SAP aperture flux and [crowding-corrected TESS PDCSAP](https://heasarc.gsfc.nasa.gov/docs/tess/UnderstandingCrowdingv2.html). Other columns are unknown. Only use `--flux-state aperture` after verifying an uncorrected stream. Use `corrected` when correction is already present. PDCSAP cannot be relabelled as uncorrected. A column name alone cannot verify the processing history of a custom table.
- Optional `--host-fraction F ERROR` requires aperture flux. Supply the share from one proposed host and its independent standard error, common to all included visits. Fit separate scenarios for different hosts. For changing apertures or dilution, split the series first. The input depth always refers to the supplied stream. No extra correction is applied to corrected or unknown data.

## Contact and noise model

Use a contiguous segment around each predicted time. A visit change or a spacing above four times the typical within-visit interval breaks a segment. Fit within two trial durations either side. Use the segment containing the prediction or its nearest overlapping segment. Never join pieces across a break.

Let D be total duration, f the flat fraction and s the fitted imbalance. The two side durations are D(1−f)(½−s) and D(1−f)(½+s). The midpoint lies halfway between first and last contact. This descriptive model does not fit stellar limb darkening, impact parameter or a physical eclipse geometry. See [Carter et al.](https://arxiv.org/abs/0805.0238) for shape observables and [Price and Rogers](https://arxiv.org/abs/1408.4124) for the effect of long integrations.

Average each linear ramp exactly by integrating its overlap with the actual exposure. Profile a free level, slope and depth using inverse variance weights. Refine centre, duration and flat fraction from several symmetric starts by damped Gauss–Newton iterations. The centre may move half a trial duration, total width is bounded to 0.5–1.65 times the estimate and the flat fraction to 0–0.98. Compare an unequal-sided fit with |s| ≤ 0.42 and a symmetric triangular limit. Prefer unequal sides above a χ² improvement of nine squared noise factors. Use the triangular limit if within two squared factors. These are diagnostic choices.

Require at least twelve samples, five on either side of both the trial and fitted intervals, three with appreciable overlap and two overlapping each slope. Withhold unsupported measurements for boundary fits, insufficient slope precision, singular covariance, strong correlation, a weak or nonphysical loss, or a competitive artifact. Require conditional S/N ≥ 3. A flat portion under two errors is unresolved. Even a well-constrained triangle cannot prove a grazing orbit. Excluded fits remain visible when possible. The diagnostics on partial events can be dominated by the imposed clock.

The joint covariance includes baseline, slope, depth and the free shape parameters. Project it through the contact derivatives and the local flux normalization. Error bars and depth intervals are one local standard error. Inflate by at least the residual RMS in formal errors and an additional positive, tapered autocorrelation sum over at most twelve lags. A strong absolute adjacent correlation (≥0.5) on either supported baseline excludes the fit. A missing lag estimate does not imply independence. The adjustment cannot model all stellar variability or slow instrumental drift. See [Pont et al.](https://arxiv.org/abs/astro-ph/0608597).

Pool depths with weights 1/σ² and divide the fitted depth by its error for S/N. The pooled uncertainty is 1/√Σw times at least one, increasing as the square root of reduced χ² when depths disagree. This assumes independent events and a common depth. Divide by the proposed host fraction only after pooling. For depth d, host variance is (σd/F)² + (d σF/F²)². A value above a complete loss is flagged in JSON. The linear approximation can fail for poorly known or very small fractions.

## Failure checks and clock

The mirror test pairs opposite sides within 0.6 median cadence, allowing each sample once. Inspect the slope of the paired residual differences, the standardized third moment of positive measured deficits and the fitted side difference separately. Moving the midpoint can mimic shape changes. [Timing and asymmetry](https://arxiv.org/abs/2407.17564) can be degenerate. Limited sampling, activity and trends can all create spurious asymmetry.

Compare the transit against a trend, jump, exponential flare and a triangular eclipse proxy on the same samples. Also fit an extra jump or flare near the largest residual, holding transit contacts fixed and refitting amplitudes and trend. A positive Δχ² means the alternative fits less closely than the transit. Extra parameters and multiple trial positions can improve χ² by chance. This is a residual inspection tool, not a classifier.

Fit centre time against integer cycle by weighted least squares near the weighted mean cycle. Inflate covariance for excess timing scatter. At offset k cycles from the reference, predicted midpoint variance is C₀₀ + 2kC₀₁ + k²C₁₁. A two-time fit has no independent leverage to test drift. Show the next three midpoint ranges at ±2 propagated errors, excluding transit duration. Withhold them when reduced χ² exceeds four, an absolute residual exceeds four timing errors or a full predicted interval spans a period. Timing uncertainties assume a constant clock and independent event errors.

The primary assignment follows the supplied clock. For up to 128 alternate endpoint counts in the period range, round intermediate cycles to the nearest linear assignment and keep strictly increasing alternatives. The `truncated` flag records a capped enumeration. This does not explore every assignment or check unobserved transits. Neither an alternative nor a small residual confirms the clock.

## Reading contacts/1

Use `--json` for records with native rows, original fingerprints, limits, selection history, per-event fit diagnostics, alternatives, pooled measurements and clocks. Absolute JDs are decimal strings. Positions in days are relative to `origin`. Per-event offsets and fitted widths are in hours. The full covariance order is intercept in ppm, slope in ppm/h, depth coefficient in ppm, midpoint offset in hours, total duration in hours, flat fraction and imbalance. Fixed coordinates have zero entries. Contact covariance is in hours squared. Clock covariance uses epoch and period in days.

Each fitted event starts at zero-based row `start`. Its model and residual arrays follow those rows for `count` entries. `largest` contains absolute row indices. Signed residuals are observed minus fitted divided by the supplied uncertainty. An unsupported event has null measurements. Inadequate coverage can be a successful scientific result. Invalid inputs and attempts to overwrite a report return exit status 2.
