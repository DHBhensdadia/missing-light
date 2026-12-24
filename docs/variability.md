# When does a baseline change a search?

Use the original light curve as a control. A precise stellar model can remove the transit, particularly when stellar variation occurs on the same timescale. Keep the search outcome, retained signal, noise controls and rejected fits together.

## Inspect a simulated active star

After [installation](../README.md), run in the checkout with new destination names.

```sh
uv run --locked python examples/active_star.py stars
uv run --locked missing-light variability inspect stars/active.json stars/grid.json --gap-hours 1 --exposure-s 600 --mask 0.43 1.2 --comparison stars/guide.json --comparison stars/blend.json --holdout stars/reserve.json --html active.html
```

Open `active.html` locally. It embeds private observation data. Use **Explore** to switch between the search, noise and activity views. Select a fit to compare the same time and fixed axes. Step through sampled events with **Next predicted dip** or focus Time and use the arrow keys. The bands mark samples inside the fitted box. The Gaussian ribbon shows one conditional standard deviation of the latent trend. Exact timestamps, measurements and mask membership follow the cursor. Inspect a flare to return to its location in the selected fit.

The example has a 2.4-day rotation, a switch to two similar spot groups, five rapid flares, a shared instrumental signal and a recurring 1.2-day dip. Compare the strongest sinusoid near 1.2 days to its double. Visit powers favor different explanations. Check which reference also shows the eclipse. The exercise is deliberately ambiguous.

For your own data, pass a prepared observation and either a [trial specification](trials.md) or its search object. Only the grid is used from a specification. For example:

```json
{"periods":[0.98,0.99,1.0,1.01,1.02],"hours":1.8,"threshold":7,"capacity":10}
```

Periods are distinct ascending days. Use a fine enough grid to limit drift over the observation. Capacity is retained for compatibility with trial tools. This comparison is before queue selection. The threshold is an exploratory score cut. Supply gap hours and actual exposure seconds. Use `--rotation-days MIN MAX` to change the stellar period interval (default 0.3 to 30 days). Add `--json` for the full report, including excluded indices, visit powers, reference screening and elapsed times.

Prefer a variability-preserving input such as SAP for activity studies. Check the original product and contamination history. Column naming alone cannot establish that a reduction retained stellar variation. Nonzero quality, missing flux and untimed rows are excluded. Usable flux is divided by its median and centred on one by subtraction. Report values in ppm are relative to this common level. Timestamps in the search are elapsed from the first usable offset. The source digest, column, normalization, cadence numbers and original TDB offsets travel with the report.

## Inspect what is being fitted

The optional `--mask EPOCH PERIOD` uses the table's TDB day offset, period in days and the grid's full duration. Use it to study an already proposed signal. It excludes those observations from activity estimates, white-noise estimates, GP updates and comparison training. It does not remove any measurement from the box search. The harmonic fits use the whole search stream with a frequency estimated outside the mask. A supplied clock gives a conditional analysis.

- **Input** searches the normalized measurements. Every branch uses a common white scale estimated from the scaled MAD of adjacent usable differences divided by √2. A floor of 10⁻¹² is numerical only. Strong correlations, quantization and gaps can invalidate significance interpretations.
- **Sequential** estimates a constant, sine and cosine at the candidate rotation frequency and its first harmonic, then searches the residual. **Joint** profiles these coefficients anew for each trial box. For flux y, positive in-box indicator h and residual projector R onto the complement of the nuisance design, the fitted loss is −hᵀRy / (hᵀRh). Its score is the fitted loss times √(hᵀRh) divided by the white scale. Sequential uses the constant-only projector on already corrected data. This is a linear Gaussian likelihood experiment inspired by [joint detection work](https://arxiv.org/abs/2504.18706). It does not integrate over unknown rotation or population priors.
- **Short GP** and **Long GP** use Gaussian processes with exponential covariance A² exp(−|Δt|/τ). Set τ to one or five grid durations within the cadence and record span. Compare amplitudes of ⅛, ½, 1 and 2 times the larger of robust scatter and white scale. Minimize innovation deviance. A scalar forward filter and backward smoother reset at gap boundaries. Each segment starts with zero mean and variance A². Uncertainty conditions on the selected kernel, white scale and normalization. A short time constant can absorb nearly the entire dip. See [efficient time-series GPs](https://arxiv.org/abs/1703.09710).
- **Comparison stars** requires a supplied clock with at least three masked samples. Pass up to 16 references in total. Reserve independent stars with `--holdout`. The fit requires matching observation IDs and usable target cadence IDs with TDB offsets within 0.45 typical spacings. Choose genuinely comparable detectors and apertures. Exclude duplicate hosts, flat or misaligned series, target copies and references with event median loss greater than both half their robust scatter and three estimated white errors of a mean. This heuristic cannot eliminate subtle [shared eclipses](https://arxiv.org/abs/1401.1240). Standardize on out-of-event values, choose ridge strength from 0.001 through 10 by four contiguous validation blocks, then refit on all out-of-event rows. An error comparison against uncorrected variance is diagnostic. Explicit holdouts never enter fitting or selection.

Search positive losses at roughly six phase steps per duration, with at least four samples inside and four outside. Time variance inside the box must exceed a single interval's maximum variance of duration²/4. This conservative check can reject unevenly sampled cases. Models share the same sampling, score threshold and periods. The search can span gaps. No data are synthesized for gaps. Periodic nuisance terms assume coherence across visits. Unavailable reductions carry a reason and contribute no vote.

## Stellar activity and noise

**Noise by timescale** uses disjoint physical bins in each segment at cadence, half, one, two and four transit durations. Require 80% nominal sample count and span, then at least eight populated bins. Scatter is 1.4826 times the median absolute deviation of bin means. Compare to white scale divided by the square root of median occupancy. Disjoint bins can remain correlated. This measure includes stellar variability and differs from mission CDPP. See [Pont et al.](https://arxiv.org/abs/astro-ph/0608597).

**Rotation & flares** estimates a floating-mean sinusoid on unmasked samples clipped at six robust scales. Test periods longer than 2.1 typical cadences through half the usable span, sampling at roughly eight frequencies per inverse span. A boundary peak needs further investigation. Compare half, peak and double periods with per-visit powers where 1.5 cycles fit, plus Pearson correlation at the nearest observed lag within 0.55 spacings and at least ten pairs within segments. Aliases and instrumental trends can dominate. See [rotation by autocorrelation](https://arxiv.org/abs/1402.5694) and [TESS rotation aliases](https://arxiv.org/abs/2603.05586).

The flare screen uses a 31-point running median per segment. Interpolation across masked points is confined to this local reference. Require two consecutive samples at least two white scales above it, a peak of at least five, and a rise of at least three relative to the lower of two preceding unmasked samples. Durations cover the flagged samples. Recurrence intervals are observed time differences, including any gaps. Sampled days count only available exposures.

[Injection recovery](https://altaipony.readthedocs.io/en/latest/tutorials/fakeflares.html) tests up to 48 clean positions per combination of two peaks (6 and 15 white scales) and two exponential decays (0.3 and 2 cadences). Use seed 79, random sub-cadence onset and an analytic exposure average. Run the trigger again in a local window with the same noise estimate, counting a peak within one sample before to two after the scheduled index. This estimates conditional sensitivity to a simplified flare shape. Impulsive flares shorter than a cadence are easily missed. Events are candidates without inferred energies.

## Repeat the searches on controls

```sh
uv run --locked python examples/transit_trial.py demo
uv run --locked missing-light trials prepare demo/trial.json --out study
uv run --locked missing-light variability audit study --gap-hours 0.5 --rotation-days 0.3 4 --json
```

The audit verifies the frozen key and participating curves. For each target it reruns selection separately on the injection and the original, inverted, block and correlated controls. Searches see no planted clock or external references. Comparison-star correction stays explicitly unavailable. The target must support the trial and all three primary searches. Original vetoes or an original threshold match to the planted clock or an alias under any reduction exclude the target. Each method uses complete five-arm pairs. Failed arms remain visible.

Compare exact threshold recoveries, control alerts, median elapsed seconds per fit and search (excluding shared rotation selection), and median fitted box depth minus planted sampled peak for recovered events. This bias includes template mismatch. The separate retained percentage projects the original-minus-injected corrected difference onto the input deficit over all samples, including missed events. A negative or amplified response is possible. A failed fit contributes no score.

For each control, take the maximum across every available reduction, period and phase. Compare the resulting family alert count and the number of exact injected scores strictly above the largest such control maximum. These empirical comparisons reuse the observed data and correlated controls. They do not estimate independent probabilities. Keep the uncorrected search and reserve fresh stars for calibration.
