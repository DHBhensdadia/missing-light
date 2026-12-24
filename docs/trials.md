# Controlled transit trials

Use `missing-light trials` to compare two methods on the same light curves at a fixed review capacity. The experiment asks whether a **new** injected clock makes it into the review queue. Recovering a clock and identifying the physical cause of a dip are separate tasks.

## Reproduce a small study

Activate the [locked environment](../README.md) and run from the checkout. Choose fresh output paths outside the repository.

```sh
python examples/transit_trial.py ../inputs
missing-light trials prepare ../inputs/trial.json --out ../study
missing-light trials search ../study/curves --method box --out ../a.json
missing-light trials search ../study/curves --method cap-bright --out ../b.json
missing-light trials compare ../study ../a.json ../b.json
missing-light trials compare ../study ../a.json ../b.json --target 'Simulated north'
```

The example creates two correlated backgrounds with an artificial flare and a gap. Each produces ten curves. Both searches should recover both implants. Inspect the bright runs on the original and the dim runs after inversion. A change in the frequency of alerts can reflect the transformation itself.

Use `--json` on any command. With `compare` it includes individual outcomes, control matches, review decisions, per-target costs, sampled depths and null diagnostics. Focusing on one target keeps its place in the full review queue. Errors exit with code 2. A successful comparison can have zero eligible targets.

## Freeze the design

Start from the generated `trial.json`. Store the plan, source tables, study directory, original submissions, comparison and software revision together. The private `truth.json` records source hashes, stage, draws, normalization, coverage and the mapping from curves to interventions. Give each method only the `curves` directory. The manifest commits to the private record and the exact curve files. The search receives sorted usable times relative to the first usable midpoint in TDB days, with flux divided by the source median. No catalogue decisions, target names or truth clocks are in the measured columns.

These are development trials. A shared timestamp pattern, repeated curves or side information can reveal relationships. Evaluate one curve at a time. Do not train on these variants or use them as independent examples. For empirical studies, first [audit the host and neighbour groups](references.md). Keep relatives, known examples and all their variants outside untouched evaluation sets. The CLI checks repeated targets, upstream files and identical normalized series within the supplied study. It cannot determine astrophysical independence.

| Field | Contract |
|---|---|
| `seed`, `block` | Nonnegative integer seed and shuffle length of 2–40,000 usable samples. Each input has deterministic streams derived from its exact bytes and the seed. |
| `search.periods` | Increasing list of 1–4,096 distinct trial periods in days, from 0.1 to 100. Freeze the grid independently of each signal. Check drift at its extremes. |
| `search.hours` | One box duration in hours, at least 0.12 and shorter than half the shortest period. At most 5,000 such durations per longest period. |
| `search.threshold`, `search.capacity` | Positive score cut up to one million and integer review cap from 1 to 10,000 per method. Calibrate comparable scores before comparing methods. |
| `sources` | 1–128 entries. Each `table` points to a [prepared observation](investigations.md), relative to the spec. At least 16 usable rows, distinct midpoints and at most 10,000 days of span. Retain native gaps. Flagged or missing measurements are excluded for every variant. Files are limited to 8 MiB each. |
| `stage`, `group` | Use `sap` for SAP_FLUX, `corrected` for an already corrected series, `simulated` for artificial data or `personal` for other supplied photometry. Assign the same short group ID to dependent systems. |
| `exposure_s` | A constant rectangular integration in seconds, positive, at most 3,600 and no longer than the injected transit. Verify it for the instrument. Cadence spacing alone cannot establish integration time. |
| `draw` | Independent uniform [lower, upper] pairs. Equal bounds fix a value. Period in days [0.1, 100], phase in cycles [0, 1], radius ratio [0.001, 0.2], impact parameter [0, 1], mean stellar density in g/cm³ [0.05, 50], host fraction of aperture light [0.001, 1]. |

One draw per target per study. Phase is relative to the first usable time. Vary the seed for additional draws and preserve dependence among repeats. This conditional transiting sample excludes some grazing geometries. It has no occurrence-rate interpretation.

## How to read the controls

**Injection.** The model uses a circular orbit, negligible companion mass and a uniformly bright stellar disk. Kepler's law gives `(a/R)³ = G ρ P² / (3π)` in consistent SI units. Projected separation satisfies `z² = b² + ((a/R)² − b²) sin²(2π Δt/P)` near inferior conjunction. The code integrates the disk intersection over 31 equally spaced exposure midpoints. It subtracts the blocked fraction of the specified host light from the normalized aperture. The original noise realization remains. Compare [transit geometry](https://arxiv.org/abs/astro-ph/0210099) and [finite integration effects](https://arxiv.org/abs/1004.3741). Limb darkening, variability of the occulted surface, photon variance changes, upstream corrections and pixel extraction are outside the model. Check convergence for short ingress.

**Impostors.** Four controlled shapes share contact timing or a shorter interior and are scaled to the same maximum sampled loss before adding noise. A central binary eclipse and a grazing chord use disk overlap. A smooth spot-like depression and a rectangular artifact probe shape sensitivity. Scale factors describe morphology tests and may exceed physically achievable dilution. If no common depth can be constructed, the key marks the comparison unmatched and the four slots carry unmodified flux. An additional ambiguous twin duplicates the injected bytes exactly, representing an alternative attribution with identical photometry. Consistent abstention is appropriate. Different predictions for twins warrant investigation of stochastic behavior, order effects and label leakage.

**Nulls.** The original retains any real signals. Inversion reflects flux about unity. Scrambling reorders whole blocks inside stretches separated by gaps over 1.5 times the median spacing. Incomplete tails stay in place. A stationary Gaussian AR(1) process restarts at gaps, using the original standard deviation and lag-one correlation clipped to ±0.98. Lags count usable samples within stretches. Inspect the lag-one and lag-five correlations, changed values, and runs above and below five original robust scatter units. These runs are proxies for extremes. They do not identify flares. [Kepler DR25](https://arxiv.org/abs/1710.06758) and [LEO-Vetter](https://arxiv.org/abs/2509.10619) illustrate why different null constructions need separate checks.

## Scoring and comparison

Both built-in methods run [Astropy BoxLeastSquares](https://docs.astropy.org/en/stable/api/astropy.timeseries.BoxLeastSquares.html) on the common grid with ten bins per duration and the SNR objective. They center on the median and scale by 1.4826 times the median absolute deviation, falling back to population standard deviation and a small floor. The second method caps positive excursions at four scale units. Both abstain on physical classification. The score is a ranking statistic under an approximate noise model.

1. Score each curve once. Rank scores at or above the cut and allow up to the common cap. If a tied group crosses the boundary, hold it and stop. The review unit is a curve, including controls. The two methods can spend different numbers of slots.
2. Require at least two cycles with two affected measurements each and a computable control contrast. The forced contrast on original flux uses the difference between out-of-transit and in-transit means divided by scatter times `sqrt(1/n_in + 1/n_out)`. Require four points in each band and two in-window cycles. Withhold the target for both methods if that score reaches the cut or either method already matched the original clock or an alias above threshold, even outside the queue. Inspect exclusions, since changing either method can change the eligible population. Weak or unreported contaminants can remain.
3. Exact recovery requires a reviewed prediction and unwrapped drift within a quarter of the injected duration at both ends of the supported span. Half and double periods are separate misses for exact recovery. A double period needs two sampled matching centers. Missed centers count supported events without an aligned predicted center. A half-period alias can align every real event while predicting extra ones.
4. Read the paired counts and B minus A change together. The recovery difference averages within declared groups then across groups with equal group weight. The exploratory percentile interval resamples whole groups 2,000 times with replacement, conditional on the selected queues. It is unavailable with fewer than two eligible groups and can collapse when all differences agree. Small or dependent samples cannot establish superiority.
5. Runtime sums per-curve search seconds. Peak bytes are the largest individual peak traced by Python. These exclude file access, initial library imports and untraced native allocations. Timing includes tracing overhead. Repeat with alternating execution order before interpreting small differences.

For an external method, produce the same JSON schema as a built-in search. Set `study` to the manifest identifier printed by preparation, give a distinct short `method` ID and a printable `environment`. Supply `predictions` keyed by every curve token. Each entry contains nonnegative `score`, `epoch` in relative days, a grid `period`, `decision` of `planet`, `other` or `abstain`, elapsed `seconds` and integer `peak_bytes`. For no clock use null epoch and period, zero score and abstention. Omission is an error. Commit predictions before opening the answer key. Comparison records submission hashes and checks study identity and coverage. It cannot prove when files were written, verify external cost accounting or prevent access to the truth on a shared machine.
