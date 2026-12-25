# Could noise, selection or assumptions explain this result?

Three local checks answer different questions. **Search** measures how often a declared search reaches an observed score under specified noise. **Fit** checks parameter uncertainty at a supplied clock. **Score** measures which signals came back and what the estimates got wrong. Keep their denominators separate.

## Try the examples

Use the [locked environment](../README.md) in the checkout. Choose a fresh private directory outside the repository. HTML embeds the results, target identifiers and source metadata. Each command also supports `--json` for the complete `reliability/1` record. Existing HTML files are protected against replacement.

```sh
uv run --offline --no-sync python examples/reliability_trial.py ../audit
uv run --offline --no-sync missing-light reliability search ../audit/search.json \
  --branches raw linear cap-bright --trials 39 --blocks 4 12 --html ../audit/search.html
uv run --offline --no-sync missing-light reliability fit ../audit/train.json \
  --clock 2457001 3.2 2.7 --origin fixed --tau-min 10 --blocks 4 12 \
  --assumptions ../audit/paired.json --html ../audit/fit.html
uv run --offline --no-sync missing-light reliability score ../audit/predictions.json \
  ../audit/answers.json --html ../audit/recovery.html
```

The generator uses [simulated transits](physical.md), illustrative host and population weights, and a separate hand-checkable scoring exercise. The exercises do not establish survey performance. Hover is optional. Select plotted points directly or use the arrow keys on the slider. Switch display without rerunning a fit.

## What can noise produce?

Declare the period and duration grid, trial count, seed and processing choices before inspection. Use a [prepared series](periodic.md). Each trial repeats the same period, duration and phase sweep, including the periodic search's coverage checks and diagnostic branches. The ranking statistic is the **largest leading score** across the selected preprocessing branches. The variability warning is retained. It does not veto a peak for this statistic. Diagnostic harmonics and residual searches do not enter the maximum. If you select on them or use a different pipeline, this calibration does not apply.

- `raw` uses sector-normalized data. `linear` removes a weighted local line per continuous run. `cap-bright` caps positive excursions at the run median plus four quoted errors. Ties use the first branch in the command. Threshold crossings and exceedances of the actual observation are separate counts.
- One independent Gaussian noise series and a separate moving-block experiment for each block length use the original times and errors. Within each experiment every branch sees the same input at a given trial index. Random streams derive from seed (default 8914), block size and trial index. The block null resamples overlapping contiguous blocks of standardized deviations from each run's weighted mean. They may contain real signals. Short blocks lose long correlations, and sparse runs give unreliable tails. No block crosses sectors or a gap longer than four median sampling intervals. A constant run or one shorter than two blocks withholds that block experiment.
- Count trials with a maximum **at least** the observation. For h such trials among N, display the [finite randomization rank](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.permutation_test.html) (h+1)/(N+1). No exceedances in 39 trials leaves a minimum rank of 0.025. The 95% Wilson interval describes the raw binomial count conditional on the simulation law. Exchangeability is an assumption. An empirical residual experiment is a stress test. Neither result is the probability that the object is a planet.
- Open **Show full scale** when the observed value is far above the ranked marks. Inspect the individual branch scores at a selected trial. In the example, resampled data can repeatedly cross the nominal detection threshold while still falling short of the observed maximum.

Use 1–10,000 trials and two to five distinct block lengths of 2–2,048 samples. A local plan allows up to two million repeated period-duration combinations and three billion sample-combination evaluations before diagnostic work. Reducing a grid after choosing the most interesting period loses the original search calibration. See the [Kepler bootstrap discussion](https://arxiv.org/pdf/1501.03586#page=20) and [DR25 reliability study](https://arxiv.org/pdf/1710.06758) for the distinction between a threshold event and a catalogue result.

## How reliable is a particular fit?

Supply an epoch in absolute JD TDB, period in days and trial duration in hours. Record whether the clock was fixed, searched or of unknown origin. The [physical model and support rules](physical.md) apply. We hold local timing alignment fixed, use the broad physical quadratic limb prior and refit the full grid under each light fraction and error model. One model uses the reported errors and the other uses exponential correlation with a supplied positive timescale in minutes (0.001–1,440). The internal lag inflation used for exploratory physical fits is removed here to avoid counting the same uncertainty twice.

**Covariance.** Within each visit the correlation at separation Δt is exp(−|Δt|/τ). Scale by the quoted errors. Leave the first standardized value unchanged and transform each subsequent value to (zᵢ − ρᵢzᵢ₋₁)/√(1−ρᵢ²). Whiten the data, model and nuisance design before projecting the local line. This is an exact factorization for that exponential law under irregular sampling. Unknown timescale, multiple noise processes, inter-visit correlations and selection uncertainty remain outside these intervals. See [Pont et al.](https://arxiv.org/pdf/astro-ph/0608597) and [Foreman-Mackey et al.](https://arxiv.org/pdf/1703.09710).

**Geometry.** Each supported grid yields 4,096 joint draws. Report marginal quantiles 2.5%, 50%, 97.5% for radius ratio k, impact b, duration in hours and scaled axis. Rank each coordinate with midranks for ties. Keep draws within the 95th percentile of maximum absolute rank distance from the median. Their enclosing box is conservative for those draws and may contain implausible combinations. Inspect covariance and the central (b < 0.35), other full and grazing families together. The report preserves weights and best fits separately. This is a finite conditional approximation.

**Numerical checks.** Compare median changes after two further refinement levels and after resampling with an independent seed. Flag shifts above 20% and 10% of the final marginal width respectively, collapsed intervals and fewer than ten effective geometric cells. These diagnostics check resolution and sampling variation. They cannot show that a model fits. A predictive check compares the actual whitened residuals with 128 simulated residual series under paired geometry draws. The simulated transit cancels in its own residual. The same local trend projection applies to both series. Examine energy, absolute lag-one correlation and the largest cumulative excursion. Paired upper-tail ranks below 0.025 or above 0.975 flag discrepancies. Multiple checks can flag valid visits by chance. See [posterior predictive checking](https://mc-stan.org/docs/stan-users-guide/posterior-predictive-checks.html).

**Depth.** At the best shape solve for common mid-transit depth in ppm. Compare the analytic conditional 95% interval with 512 [moving-block](https://arch.readthedocs.io/en/latest/bootstrap/timeseries-bootstraps.html) residual refits per block length, separately resampled within each visit. Fewer than two blocks withholds the interval. Fewer than five warns about limited support. The instantaneous and fixed-slope variants change one measurement choice at a time. A search box measures average loss across a window. It can substantially underestimate peak depth on a grazing path.

### Paired host estimates and alternative priors

Omit `--assumptions` for unit light fraction without a host budget. Otherwise edit the generated `paired.json`.

- Match `target` and give `reference` and the flux correction `state` from the [physical walkthrough](physical.md). Each of 1–256 `components` pairs a host name, positive `radius_solar`, light `fraction` and positive `weight`. Use at most four distinct fractions, each at least 0.001. Dilution requires uncorrected aperture data. Preserve joint rows. Weights are supplied externally and normalized across rows. A missing conditional fit withholds the entire budget.
- Every fraction uses its own geometry draws. The three additive terms in log companion radius are log(k√f), log(stellar radius in Earth radii) and −½ log f. Summing all entries of their covariance matrix includes shared variation. Compare this to the diagonal alone and to the independent calculation of within-host plus between-host variance. These terms describe sensitivity. They do not uniquely assign causal contributions.
- Set `ranking` to null or supply an independent challenge with a reference and 2–12 hypotheses. Each hypothesis has an ID, log evidence and positive prior weight. Each of 1–12 alternatives names a factor (`star_count`, `binary_rate`, `eccentricity` or `dilution`) and gives a positive odds multiplier per ID. Supply comparable external evidence under a common data model. If a change affects the likelihood itself, recompute the evidence separately.
- Add log prior weight to log evidence, then move from baseline to each alternative by adding t times log multiplier for t from zero to one. Check all pairwise crossings, preserving leading intervals and ties. In the example a binary weight multiplier of 2.5 reverses the starting 65:35 ordering. These illustrative hypotheses are independent of the physical grid. No external population rates are inferred. See [TRICERATOPS](https://arxiv.org/pdf/2002.00691) and [RAVEN](https://arxiv.org/pdf/2509.17645).

## Which signals and estimates survived?

Keep the key inaccessible to the search. Freeze the study, method, interval level and submitted bytes before opening the key. The evaluator binds those bytes to the answer file with SHA-256. This guards against a mismatched run. A digest cannot prove that the search was blind. Use the [reference partition safeguards](references.md) for a real holdout.

1. In `predictions.json`, supply `study`, `method` and a list of cases. Every target has an ID and an alerts list, including an empty list for no detections. Each alert has an ID, decimal strings for `epoch_bjd` and `period_days`, and `estimates` mapping each reported parameter to [lower, central, upper]. Use absolute BJD TDB throughout.
2. In `answers.json`, supply the same study, `submission_sha256`, common interval probability `level` and matching case IDs. Each case supplies `noise`, decimal `start_bjd` and `end_bjd`, and `signals`. Give each signal an ID, Boolean `known`, geometry group, decimal clock and `duration_hours`, plus numeric `values`. Permitted measurement keys are `k`, `b`, `axis`, `radius_earth`, `period_days`, `duration_hours` and `depth_ppm`. The signal clock supplies period and duration truth. Limit each file to 500 cases and each target to ten alerts and ten signals.
3. Compare first and last unwrapped centre errors over the declared span to one quarter duration, requiring at least two centres for an exact or half-period match and two aligned centres of one parity for a double period. This tests ephemerides over the stated window. Cadence gaps require a separate support audit.
4. Optimize all matches per target together. Maximize exact matches first, then total assignments, then minimize summed endpoint error rounded to microseconds per edge. Preserve ties as ambiguous. Uncertain truth and short spans stay outside the eligible denominator. A harmonic does not get exact parameter credit. Unmatched alerts need separate review.
5. Compare signed error (estimate minus truth), mean absolute error, interval hits among measured exact matches and recovered-and-covered fraction among all eligible truths for each parameter. Keep missing estimates visible. Group by noise and geometry. The example has two exact matches, one harmonic, one miss, one uncertain signal and one unmatched alert. Only one of the four eligible signals has a covering k interval.
