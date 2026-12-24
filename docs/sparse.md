# Sparse transit evidence

Start with a single dip, a pair of events or an independently proposed clock. The command reports candidates for inspection. A high score can also come from stellar variability, a binary, contamination, detrending or a change in the instrument.

## Try the four simulations

From an installed checkout, choose a new directory outside the repository. Keep the reports private. They contain measurements and source metadata and work offline.

```sh
uv run --offline --no-sync python examples/sparse_trial.py ../sparse-visits
uv run --offline --no-sync missing-light sparse ../sparse-visits/pair.json \
  --html ../sparse-visits/pair.html --json > ../sparse-visits/result.json
uv run --offline --no-sync missing-light sparse ../sparse-visits/partial.json \
  --html ../sparse-visits/partial.html
uv run --offline --no-sync missing-light sparse ../sparse-visits/ramp.json
uv run --offline --no-sync missing-light sparse ../sparse-visits/timing.json \
  --timing 2457000.75 1.5 2.4 60 --controls 128 --seed 168 \
  --html ../sparse-visits/timing.html
```

- In **pair**, the two supported dips are 12 days apart. The 6-day period predicts a well-covered dip that is missing. Both intervening predictions for the 4-day period fall in gaps. Compare all three forecasts in the period selector. Neither of the two retained periods has a measured probability.
- **Partial** ends during a drop. Inspect the event with the missing later baseline. The observed depressed samples span at least 2.76 h under the assumptions below. **Ramp** has a strong alternative explanation at the same boundary.
- **Timing** has eight imposed offsets of 0, 30, 60, 30, 0, −30, −60 and −30 minutes. Select a cycle to see its local support. Two hit the edge of the grid. Reaching an edge leaves the offset beyond it unconstrained.

Use the event selector and arrow keys on the exposure slider, or tap a plot to inspect its nearest measurement. Select a period or tap its row to see tests at earlier predicted times and the next three windows. The shaded area is beyond the observations. Closely spaced marks can share a pixel. Use the text or JSON for exact results. The method dialog includes input fingerprints.

## Use your own measurements

Use a [periodic search specification](periodic.md) with exposure midpoints in TDB, exposure lengths in seconds and uncertainties in ppm. Preserve the actual timestamps, quality flags and masks. Check the normalization, clock and instrument release before interpreting a dip. An incorrect uncertainty changes both candidate selection and the apparent sensitivity to missing events.

Choose `duration_hours` for the events of interest. The scan uses `threshold` as a formal score cut and `drift_fraction` as a limit on grid spacing. The period bounds restrict integer cycle counts. Stellar density and depth limits are retained as input metadata. They impose no prior here. An optional `--pair 1 3` selects two ordered, supported event numbers from the same search. Changing the data or limits can change the numbering. With no explicit pair, the first and last eligible dips are compared. Inspect other combinations separately in a system with multiple signals.

Use `--timing JD_TDB DAYS HOURS MINUTES` with an absolute epoch, period, duration and maximum absolute offset. This is a separate conditional test. Record the clock and the range of offsets before examining the timing results. Trying several clocks, seeds or masks adds selection effects. The control statistics below do not correct for those choices.

## How to read sparse/1

The JSON includes the input fingerprints, limits, retained rows and segment ranges. Dates labelled JD are decimal strings. Other absolute positions such as `center` on a local event and `day` on a prediction are days from `origin`. Future windows use absolute JD strings for `start`, `center` and `end`. Row indices are zero-based. Event numbers start at one.

### Event evidence

Split at visit boundaries and spacings above four times the median within a visit. For each duration D try centres spaced by at most D/12. In a window of radius 2D fit a free level, slope and loss with inverse variance weights. The [central template](templates.md) averages over each exposure. Require at least eight samples, three with appreciable overlap and four outside on one side. The score is the fitted loss divided by its formal standard error. `valid_trials` counts evaluable fits, `crossings` counts trials above the cut and nearby peaks are grouped before refining each centre at fixed duration. Distinct overlapping events can collapse to a single peak.

The strongest competing step, ramp, outlier or linear trend uses the same samples. The change in χ² is positive when the dip fits better. A margin at or below six times the squared residual scale leaves the artifact explanation open. This is a screening rule. Model selection, the trial bank and the fit to the noise prevent a direct significance interpretation. The local scale is the median absolute deviation of standardized residuals times 1.4826 with a floor of one. Check both local and detrended segment correlations away from the events. Absolute lag-one correlation of 0.5 or higher withholds an otherwise eligible anchor. Missing correlation estimates are reported as null.

Four exposures on each side are required for a timed candidate. Timing precision projects the time derivative off the fitted level, slope and depth, scales for scatter and uses a D/240 floor. Uncertainty beyond D/4 makes an anchor ineligible. For a partial event the fitted centre is a template coordinate only. Its reported JD and timing precision are null. A separate fit to out-of-event exposures extrapolates the baseline. For losses exceeding three propagated errors, the separation of the inner exposure edges bounds the visible span and the largest margin bounds peak depth. This assumes a single continuous dip, a valid linear baseline and independent measurement errors. These pointwise margins have no simultaneous coverage guarantee. No period follows from one event.

### Period family

Require anchor widths within a factor of 1.6 and depths within four combined errors. For separation Δ and integer n test P = Δ/n inside the search limits, with P at least four times the longer duration. At cycle k the predicted centre is the first time plus kP. Combine the two timing errors in quadrature with weights 1 − k/n and k/n, assuming independent errors and a constant period. For each mode retain a ±2 error period interval and separate future centre windows widened by half the shorter duration. Intervals can overlap. Never average the modes.

Test extra predictions against the shallower of the two depths reduced by twice its scaled error at each anchor, using the shorter width. For a challenge all 17 grid positions spanning ±2 timing errors must have usable baselines and enough sensitivity to exceed the cut. The measured score must be below three and at least four below the expected score throughout. A broad, broken or noisy window can remain inconclusive. A gap adds zero penalty. A dip at one position does not prove a common origin. The reported penalty sums the weakest fixed-depth χ² challenges across missing events. It is a diagnostic. Depth changes, timing shifts, shape errors and correlations can invalidate it. A challenged period remains inspectable.

### Flexible timing

Use 17 offsets across the requested band. Require two flanks, support at every offset and at least three usable cycles. Keep skipped cycles explicit. For a regular clock search the rounded lines between all pairs of endpoint offsets. For the flexible clock maximize the sum of local scores by dynamic programming, limiting the change per cycle to the requested maximum offset. Divide both sums by the square root of the number of usable cycles. The local profile spans grid positions within one unit of the maximum squared positive score. This can include separated peaks and is conditional on the trial duration.

Repeat both searches on the same independent Gaussian draws and again on blocks from standardized off-event residuals. Use blocks up to eight samples from individual flanks. Also add the best linear train at its fitted common depth to the same draws via the filter inner products. Compare the observed flexible score and gain with the noise maxima and the gain with that from the regular injection. Tail fractions are (1 + exceedances including ties)/(1 + trials). A candidate must pass the score cut and all three comparisons at 0.05 or below in each family. Withhold promotion for strong pooled adjacent correlation or insufficient noise support. The raw result, alert counts and extra threshold crossings remain available.

These finite simulations are conditional diagnostics. Blocks can miss slow changes, a fitted regular train is only one null model and a few cycles cannot characterize correlated noise. A timing candidate requires independent follow-up. No calibrated survey false alarm probability or orbital dynamics are inferred.

## Work limits

Use up to 16 visits and 40,000 input samples. The local scan allows 120,000 centres across all widths, 24 million sample contributions and 64 distinct peaks. Narrow the period range if the family exceeds 128 modes or the estimated 4,000 cycle checks. Timing accepts periods of 0.05–1,000 days longer than four durations, durations of 0.01–240 h and offsets up to half a duration. Use 32–1,024 controls per family and an unsigned 32-bit seed. Limit the timing span to 256 cycles, 65,536 cycle-draw pairs and six million sample-draw pairs. The command refuses existing HTML files. A failed command returns exit status 2.
