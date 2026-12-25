# What else could produce the dip?

Use `vet` after finding a candidate or receiving a predicted ephemeris. It compares five explanations at the supplied clock. It does not decide which star dimmed, estimate a mass or validate a planet. Keep the report with the private observations.

## Follow a deliberately ambiguous case

From the checkout with the installed environment active, choose new paths for the controls and reports.

```sh
python examples/vetting_trial.py /tmp/eclipse-controls
missing-light vet /tmp/eclipse-controls/binary/spec.json \
  --clock 2457005 2 3 --origin fixed --html /tmp/eclipse.html --json > /tmp/eclipse.json
missing-light vet /tmp/eclipse-controls/active/spec.json \
  --clock 2457005 2 3 --origin fixed --rotation-days 3.37 --html /tmp/spots.html
missing-light vet /tmp/eclipse-controls/alternating/spec.json \
  --clock 2457005 2 3 --period-error 0.06 --html /tmp/uncertain.html
```

The synthetic `graze` and `binary` controls scale two uniform-disk chords to the same 2,600 ppm peak. In one run with the defaults, both preferred a 20% flat fraction. Their fitted depths were about 2,532 and 2,498 ppm. Shape alone leaves both explanations open.

1. In the binary report, follow **Strongest dip** to about 0.672 cycles. The injected second dip is at 0.67. **Brightening** finds the upward control near 0.29. A hot planet can have a measurable occultation and eccentricity can displace it from half an orbit.
2. Select **Next dip**. Near 0.37, the sector-only depth is close to zero. A large apparent dip emerges after correcting for two smooth harmonics. There is no third injected event. Inspect baseline sensitivity and neighbouring peaks before interpreting a maximum.
3. Under **Individual visits**, move through the gaps using the arrow keys. Compare the score without each event with the expected score for a constant source of dips. Try `weak` and `artifact`. Losing sensitivity when dropping a genuine weak visit differs from nearly all the evidence coming from one event.
4. In the active case, compare the joint model with both single models. Read the bump scores at cycles −1 and 5 and try the planet with active regions explanation. The `wave` control instead favours a smooth model over a dip.
5. Re-run the alternating case without the period error. At a fixed period the difference is resolved. With the supplied error the cycle labels can change and the contrast is withheld. Select a hypothesis for its evidence, countercheck and a follow-up observation.

## Supply an observation

Reuse a [prepared periodic specification](periodic.md). Supply a JD TDB midpoint, a period in days and total duration in hours. The search bounds inside the specification are not a new search request. Use `--origin searched` for a clock chosen from the measurements, `fixed` for a predeclared clock or leave the origin unknown. A searched clock remains selected even if the subsequent calculation is deterministic.

Use `--period-error` in days for parity sensitivity, with zero meaning conditional on the supplied period. Use `--rotation-days` for a trial from independent evidence or a [variability analysis](variability.md). Reusing the same data makes this comparison exploratory. For absolute size, pass the same host file as in the [physical fit](physical.md).

```sh
python examples/physical_trial.py /tmp/host-controls
missing-light vet /tmp/host-controls/train.json --clock 2457001 3.2 2.7 \
  --assumptions /tmp/host-controls/hosts.json --html /tmp/host-review.html
```

The HTML is self-contained. Select Night, Paper or Mono and use Method & source to inspect the clock, fingerprints, replay settings and motion preference. The file must be new. JSON format `vet/1` preserves the inputs' identifiers, coverage audit, measurements, model comparisons, maxima and explanations. Row spans refer to zero-based time-sorted usable samples, ending just before the second index. Retain input files to reproduce the analysis. A null measurement means unavailable.

## How to audit the evidence

### Fixed clock and influence

Only a contiguous visit with data on both sides and in transit enters the local fit. The coverage log includes missed cycles. Timing offsets come from the independent alignment in the physical analysis. Local depths undo that alignment. A weighted fit projects out each visit's level and slope and uses its baseline scatter and lag inflation. Choose one common exposure-integrated trapezoid by the largest improvement for nonnegative depth over three durations (85%, 100%, 115%) and six flat fractions (0 to 0.95). The signed individual and pooled depths use this same shape even for weak visits. Formal errors condition on that choice.

Cycle zero is even. At twice the period nominal centres fall at 0 and 0.5. Compare inverse-variance means with each group's standard error inflated by the square root of reduced χ² if greater than one. Check the nearest cycle for each nominal midpoint over the period ± three standard errors at a fixed epoch. Ambiguity suppresses the difference. This cannot propagate epoch covariance, transit timing variations or unlisted period aliases.

For each omitted event or sector, the expected score equals the pooled score times the square root of the retained fraction of inverse variance. Compare removed and retained depths using their combined formal error. This is a sensitivity check conditional on the shared shape. It does not imply independent noise between visits.

### Smooth modulation and local structure

Refit each model holding out one whole cycle, including estimating sector normalization on training samples. Require training coverage in the held-out sector. Select two-harmonic waves at half, once or twice the orbital period and any supplied rotation. Compare with a nonnegative dip of the declared duration at three flat fractions and their joint fit. Select templates on training χ² and evaluate the same visit rows in every model. Lower summed test χ² indicates better prediction for these windows. Overlapping training folds preclude interpreting the difference as a likelihood ratio.

The separate out-of-event fit reports amplitudes and phases. With at least five visits and sufficient phase coverage, compare depths with a sinusoid at the trial rotation. The interior rise score is the largest positive-going sum of three adjacent standardized residuals divided by √3. Shape error, flares and spots can all yield high scores. These selected diagnostics have no single-test significance interpretation.

### Remaining phases

Exclude exposures touching the inner 0.75 durations on either side of the primary. Fit midpoint boxes of half, one and one and a half durations with sector offsets and two orbital harmonics using weighted least squares. The even grid has at least eight positions per duration. Each supported box needs two separate cycles, each sampled in both outer quarters. Partial rows may add information after this check. Compare with the primary box on the full series. Positive scores indicate dimming. The second ranked dimming excludes overlap with the strongest. The sector-only depth checks sensitivity without adding a search branch.

Replay the maximum absolute score across every supported phase and width under independent standardized Gaussian noise and each moving-block residual model. Refit the nuisance coefficients in every trial. Blocks stay within uninterrupted off-primary runs. Runs shorter than two blocks get a random sign as a whole. Review their contribution, especially with sparse or strongly correlated data. Defaults use 99 trials per family, blocks of 4, 12 and 36 samples and seed 1771. Adjust `--blocks`, `--trials` and `--seed` to probe other timescales.

The empirical tail rank is (exceedances + 1) / (trials + 1). JSON includes Wilson intervals for the raw crossing count. Multiply each box error by the largest family 95th percentile of absolute maxima for the displayed depth reference. It is a score-equivalent depth, not a recovery guarantee. Signals in resampled residuals, nonstationarity, block choices and period selection can change these results. Test [search reliability](reliability.md) separately.

### Size ambiguity

For each host, flux fraction and limb prior the physical model returns conditional radius percentiles. Compare the middle interval with discovery measurements of [TrES-1](https://arxiv.org/abs/astro-ph/0408421), [TOI-4776 b](https://arxiv.org/abs/2503.05115) and [OGLE-TR-122 b](https://arxiv.org/abs/astro-ph/0501611), using nominal equatorial Jupiter and Earth radii of 71,492 and 6,378.1 km. These three examples illustrate overlap. They are not population boundaries. A luminous companion can violate the dark-companion fit itself. Follow up with localization and velocities.

### Limits and further reading

Use at most 128 cycles and 32 supported local visits containing up to 6,000 samples. The phase grid is capped at 8,192 positions and the replay budget at 120 million row and box evaluations. Choose 39–999 trials and two to five distinct block lengths between 2 and 2,048 samples. The period must exceed four durations.

The comparisons draw on [Kepler data validation](https://arxiv.org/abs/1803.04526), [DR25 model shift](https://arxiv.org/abs/1710.06758), [LEO-Vetter](https://arxiv.org/abs/2509.10619), [spot crossings](https://arxiv.org/abs/1306.0739) and the [WASP-100b occultation](https://arxiv.org/abs/2001.10580). The thresholds and replay procedure here are specific to this implementation.
