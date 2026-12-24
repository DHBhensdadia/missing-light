# Periodic dips across observing visits

Run from the checkout after installation. Choose a new local directory outside the checkout. The HTML works offline and embeds the search result, including observation data. Keep the HTML and JSON private.

```sh
uv run --offline --no-sync python examples/periodic_trial.py ../visits
uv run --offline --no-sync missing-light periodic ../visits/search.json \
  --clock 2457000.41 1.713 1.92 --html ../visits/review.html \
  --json > ../visits/result.json
```

The example plants a 3,200 ppm dip every 1.713 days in two simulated visits with unequal errors and missing intervals. Expect a leading period near 1.713 days. Omit `--json` for a summary. Optional `--clock` adds an epoch in absolute JD TDB, period in days and duration in hours for separate inspection. It has no influence on the search or its outcome. An existing HTML file is protected from replacement.

## Inspect the result

1. Open the report. Select a marked peak or choose a **Clock**. Half and double periods are refitted independently when supported, including outside the requested limits. The periodogram covers the requested search only. Compare the timing of predicted dips against the same observation dates.
2. Use **Next miss** and inspect **Cycle**. The contact strip spans the predicted duration. A partial event can still carry useful information. Gaps between visits count in the global event list. Sector totals cover their own dated spans, so adding those counts can miss gaps or double count an event across sectors.
3. Switch between the full orbit and the transit close-up. Select a bin and step through **Contributor**. Check the original dates, cadence, cycle count and largest share of weight from a single cycle before trusting a bin. Full orbit uses 96 bins. Close-up uses 48 across three durations.
4. Inspect **Harmonic review** and **Search limits**. Use the sliders with arrow keys. Read the weakest coverage alongside the strongest peak. The period and depth estimates are discrete search results with formal errors conditional on a template.

## Prepare a search

Use [prepared observations](ingestion.md) of the same target, flux column and unit, one table per distinct visit. Start from a trusted local specification. An example with a common uncertainty follows.

```json
{
  "sources": [
    {"table": "visit-1.json", "exposure_s": 864, "uncertainty_ppm": 510, "mask": [209]}
  ],
  "period_days": [0.77, 3.7],
  "duration_hours": [1.44, 1.92, 2.4],
  "density_g_cm3": [0.6, 2.1],
  "depth_ppm": [1800, 10000],
  "drift_fraction": 0.12,
  "threshold": 8
}
```

Table paths resolve relative to the specification. Give each visit its rectangular exposure length in seconds and positive errors in ppm, either one value or an array in original file order including rejected rows. Convert absolute errors using the same usable flux median as the visit. Supply integer cadence IDs to exclude. Missing times, missing fluxes and nonzero quality flags are excluded. Duplicate dates and materially overlapping usable exposures are rejected. The tool normalizes each visit by its usable median and converts to ppm. It preserves absolute TDB dates and computes offsets relative to the earliest dated row. Review baseline trends and the effect of [detrending](baseline.md) separately.

Local bounds include 16 visits, 40,000 input rows, 10,000 days, 12 widths, 12,000 period trials, a 5,000 cycle budget, 150,000 phase tests per period and 300 million estimated sample and phase visits for the primary grid. Very broad grids can produce large reports. Narrow the domain if rejected and retain all attempted domains when interpreting results.

## What was measured

The [box least squares](https://arxiv.org/abs/astro-ph/0206099) score is the outside minus inside weighted mean, divided by the square root of the sum of reciprocals of their total inverse-variance weights. Each fit needs at least four midpoints in each group and two sampled cycles inside. Weights below a trillionth of total support in either group are numerically unsafe. Positive scores favor dimming. A maximum over correlated trials requires separate false-alarm calibration.

The grid includes both endpoints. For period P in days, let N be the rounded-up span in periods plus one. A step at most 2 × drift fraction × guiding duration in days / N bounds the accumulated timing slip to the closer endpoint. The guide uses the shorter of the minimum explicit width and the central circular small-companion duration at the high stellar density bound when available. The density interval provides context. Grazing, eccentric and timing-variable events can depart from it. At each period the search excludes widths at least a quarter period and samples each remaining width with ceil(6P / width) evenly spaced phases in common units. Phase discretization adds up to a twelfth of a width in timing error.

The report retains up to five separated local maxima. At the leading and half-period fits, an alternating flag requires at least two cycles per parity, both losses at least four formal errors deep and a difference of at least four errors accounting for the common baseline. A second search masks the leading boxes and checks periods within 6% of half or double. A near-ratio pair needs a threshold crossing in at least three residual cycles and accumulated drift exceeding both widths. Both diagnostics can fire or remain ambiguous. Exact commensurability, masking and aliases can hide a second signal. Neither flag identifies the astrophysical source.

For event visibility the tool intersects rectangular exposures with predicted contact intervals and measures their union. Even short readout gaps can make an event partial. Single-exposure sensitivity uses the fraction of each exposure inside the event times minimum depth divided by the sample error. The combined event limit fits one event against a floating level using overlap fractions f and all retained weights w. Its information is Σ(w f²) − (Σ(w f))² / Σw. The depth limit is the score threshold divided by the square root of this information. This idealized estimate assumes an isolated event and independent errors. The separate search uses midpoint boxes, so long integrations can dilute real transits.

## Interpret a quiet search

The `periodic/1` JSON retains specification and source digests, sectors, rows, grid and phase counts, noise checks, harmonic evidence and alternatives. Fold and event indices refer to the zero-based sorted rows. Check `threshold_crossed` separately from the status.

- **Failed** indicates a processing error such as invalid input or exceeding the grid budget. With valid CLI syntax, `--json` reports a reason and the command exits 2. Completed searches exit 0.
- **Unresolved variability** takes precedence when the scaled median absolute normalized flux residual exceeds twice the stated errors or the absolute lag-one correlation reaches 0.5. The latter uses standardized flux clipped at ±3 after excluding leading box samples, on adjacent pairs within 10% of the median step in each visit. It needs 30 pairs and nonzero variance. This heuristic can miss [correlated noise](https://arxiv.org/abs/astro-ph/0608597). Inspect retained peaks even when flagged.
- **Unresolved candidate** records a threshold crossing without that warning. Instrumental effects, binaries and blended sources can also produce dips.
- **Sensitive null** requires no crossing, a measurable lag check without a warning, no excluded widths and exposures no longer than half the shortest width. For every period and width at least 90% of phases must have support, formal sensitivity and sufficient response to adding the minimum depth to that same template. The score increases by depth / formal error. This is monotonic over the declared depth interval, so the lower end controls sensitivity. The interval does not truncate measured depths.
- **Insufficient coverage** means the available support or noise diagnostics cannot sustain that negative result.

The same-template response assumes fixed normalization and sampling. It cannot measure blind recovery between grid points, survey completeness or the probability a planet is absent. Use [controlled trials](trials.md) with independent injections and realistic backgrounds before making population claims.
