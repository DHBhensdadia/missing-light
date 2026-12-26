# Which observation could distinguish the hosts?

A dip in a blended aperture can fit a shallow planetary transit or a deep eclipse on a faint star. `missing-light challenge` predicts how much light each proposed source would remove in another aperture and how the centre of light would move. Save the predictions before opening the independent observation. The comparison is conditional on the supplied field, clock, scenario priors, noise and instrument response.

## A controlled experiment

From the checkout with the [locked environment](../README.md) active, choose a fresh directory.

```sh
python examples/host_challenge.py experiment
cd experiment
missing-light challenge study.json --save frozen.json --html plan.html
```

Open `plan.html` offline. The training event removed 1,000 parts per million of the total light. The target supplied 80% of the original light. The faint system supplied 0.2%. A planet on the target could remove about 0.125% of its light, while the faint system would need to lose about half of its own.

Select **rotated**. The target now supplies 90% and the faint system supplies 0.02%. With constant intrinsic loss, these scenarios predict about **1,125 ppm** and **100 ppm** respectively. Select **repeat** to see what happens when both light fractions stay the same. Use **Largest separation** to return to the design that best separates the leading two scenarios in the joint comparison.

Now open one independent observation.

```sh
missing-light challenge study.json --reveal frozen.json rotated.json --html result.html --json > result.json
```

The later dip is only 100 ppm. It favours the faint system. The motion-only comparison remains undecided. Select a row for its fitted radius ratio, loss and model weight. Switch the plotted quantity to see both motion components. The bars span one predictive standard deviation. The measured line uses the planned uncertainty. **Hide observation** restores the training comparison on the same scale for inspection. The original pre-observation report is the independent record.

Try alternative outcomes separately against the same frozen forecast.

```sh
missing-light challenge study.json --reveal frozen.json repeat.json --html repeat.html
missing-light challenge study.json --reveal frozen.json changed.json --html change.html
missing-light challenge study.json --reveal frozen.json contradiction.json --html poor.html
missing-light challenge study.json --reveal frozen.json gap.json --html gap.html
```

The repeat gives little leverage. The changed event strongly favours allowing a new loss. The contradiction defeats the absolute fit check even though one scenario takes almost all the relative weight. A missing observation leaves the forecast unscored. The repeat and changed files represent mutually exclusive outcomes of one visit.

## Prepare a study

See [the example generator](../examples/host_challenge.py) for the complete input. Use JSON up to 8 MiB per file. Each study has one target, one band and an independently determined positive period in days. Keep these data private. The files include star identifiers, model assumptions and observation details.

| Field | Meaning |
|---|---|
| `target`, `band`, `source`, `simulated` | Canonical target ID, passband, provenance and a boolean simulation flag. Include the target among the field stars. |
| `period_days` | Fixed clock from 0.01 to 36,525 days. The training midpoint defines phase zero. |
| `training` | One visit with a response, covariance and observed vector. |
| `designs` | One to twelve prospective visits with the same star IDs. Each has a response and covariance. Measured values are forbidden. |
| `scenarios` | Two to sixteen physical hypotheses. Provide a distinct name for each. |
| `calibration`, `sigma_mag` | Star whose photometric calibration is uncertain, and its positive one-sigma error in magnitudes. |
| `controls` | Optional object with a `source` and a list of `maxima` from matched null searches. Omit when unavailable. |

Each visit has a unique short `visit` ID, integer `sector`, short `mask` ID and a `mid_jd` decimal string in full BJD TDB. A design must be at least one cycle later within a tolerance of 0.01 cycle. Timing variation, aliases and clock drift require independent checks before use. A common passband and consistent depth convention are essential. Measure a single isolated eclipse. Never count different masks on the same frames as independent observations.

* **Response** maps each field star to `[captured rate, column, row]`. Use nonnegative total out-of-eclipse light in that aperture and the **in-aperture light centre** in pixels for each source. Use the same detector coordinates within a visit. The next sector may rotate. A source can contribute zero in an aperture. Keep other sources of light in the response even if they have no occurrence model. Model an unresolved pair by its combined system flux.
* **Observed** is `[diluted depth in ppm, column motion in millipixels, row motion in millipixels]`. Positive depth means lost light. Motion is the event centre minus the predicted unocculted centre. Retain both signs. Do not combine crowding-corrected depth with raw flux fractions.
* **Covariance** is a symmetric positive definite 3 × 3 matrix for this vector, in products of the corresponding units. Include uncertainty from registration, calibration and correlated noise where defensible. The predicted uncertainty of a future visit is fixed before reveal. If the data do not meet it, report missing support or plan a different test. Shared systematic errors between visits require a separate joint model.

The separate reveal JSON contains exactly `visit`, `sector`, `mask`, `mid_jd`, `target`, `band`, `simulated`, `source` and `observed`. Copy the planned identity exactly, including the midpoint string. Set `observed` to null for a gap. Report sources truthfully. The program cannot check how a prepared summary was made.

### Use a TESS pixel study

To derive the input vector from a [pixel study](pixels.md) on the pipeline mask, run

```sh
missing-light challenge first-pixels.json --moments first > first-moments.json
```

Copy its `training` object into your study. Keep the target ID, T band and simulation flag consistent. Inspect the pixel hash, motion flags and model-to-measured light ratio. Supply a calibrated response for each prospective visit independently of its event. Once the forecast has been saved, you can give the CLI a second pixel study directly.

```sh
missing-light challenge study.json --reveal frozen.json later-pixels.json --pixels later --html later.html
```

Here `later` is the design's visit ID. Its mask must be `Pipeline`. The pixel route uses the [protected control prediction](localize.md) and propagates the same loss errors into depth and two centroid components through a Jacobian. It conditions on the reference image and approximates the pixel errors as independent. Missing pointing support, moving tracks and singular measurements block this comparison. The largest eigenvalue of the measured covariance whitened by the planned covariance must be at most one within numerical tolerance. Scores still use the frozen covariance. Model the actual response carefully, especially for an incomplete scene. This command does not establish response accuracy.

## Physical and statistical interpretation

Each scenario specifies `name`, `host`, `family` (planet, binary, hierarchical or background), positive relative `prior`, independent likelihood factor `constraint` from zero to one, radius ratio bounds `k_min` and `k_max` in (0, 1], fixed `impact` and `brightness`. The last two values are the projected separation in primary radii and the secondary-to-primary surface brightness ratio. A planet must be dark. Set the constraint to one without external information. A zero excludes that scenario. Divide prior mass among alternatives representing the same population. Do not reuse an aperture measurement as a prior or independent constraint.

For each scenario, integrate over 1,024 midpoint cells uniform in squared radius ratio. For uniform stellar discs with overlap area A in units of the primary disc, the intrinsic loss is A/(1 + Jk²). J is the brightness ratio. The aperture depth d is that loss times the host's captured light fraction. For a baseline centre C and source centre H, the predicted displacement is d(C − H)/(1 − d). The simulated radius ratio is an effective eclipse geometry. An averaged window must use a representative effective loss. This simplified model omits contact timing, limb darkening, variable contamination, multiple eclipses and secondary motion within an unresolved source.

* **Forecast and score.** Joint Gaussian weights use depth and motion once. The model integral times its stated prior and constraint gives the relative scenario mass. Each prediction propagates the training distribution into the future mask and adds its measurement covariance. The interval is a moment summary. Scoring uses the full discrete mixture. Larger natural log predictive density favours closer forecasts for the same data and units. Compare the two strongest training scenarios by their predicted displacement in the joint space, counting future measurement variance once. A separation below two noise units is weak. Equal fractions remove changing dilution as evidence, even if directional motion is informative.
* **Host and cause.** Sum scenarios per host. A conditional assignment needs training depth at least three standard errors, two active hosts, at least 95% host mass, at least four effective integration nodes, best supported scenario χ² at most 16 and a gap of at least four in χ² to another host. A new independent effective loss for the same scenario gaining more than ln(10) also prevents assignment. These are screening choices. Very narrow likelihoods need finer modelling. The motion-only arm uses the marginal two-channel covariance as an alternative baseline.
* **False positives.** The reported share sums the active nonplanet families conditional on the supplied astrophysical library. With no competing planet or nonplanet family it is unavailable. The report repeats the calculation omitting one family at a time and warns when no adequate fit survives. It cannot assign odds to unknown causes. A separate fixed-clock Gaussian tail compares the vector with zero. Optional detector controls must be independent maxima of the same whitened three-channel squared distance under the same search and preprocessing. The training control rank uses (exceedances + 1)/(trials + 1). Neither tail is an astrophysical posterior or a population false-alarm rate.
* **Sensitivity.** Changing one magnitude by Δm scales that star's captured rates by 10^(−0.4Δm) in every visit. Recompute every fraction and light centre, then refit. Search both signs to three standard deviations in 0.05 steps, bisect the first bracket on each side and report the nearest sampled reversal of the leading scenario. Narrow reversals can fall between steps. A change in leading scenario need not change the supported host. This is a one-dimensional calibration path through linked measurements.

**Unmodelled sources.** The assignment check also considers every listed star without an active scenario, including one whose scenarios were all excluded. An unmodelled star cannot lose more than its captured light. For any total fractional loss d, the displacement in millipixels is 1000 × d / (1 − d) times the vector from that star to the original centre of light. For each observed visit the check intersects these physical limits with the measured depth and both displacement components at four marginal standard deviations. The motion-only comparison omits the depth constraint. A source absent from every observed aperture cannot be the cause.

A joint squared residual of at most 16 requires every marginal residual to be within four standard deviations, even with covariance. The converse need not hold. Each visit gives an interval of possible intrinsic losses. If a common loss on an omitted source remains possible across all observed visits, the assignment is withheld. A star that passes each visit separately but requires a change of loss appears in `variable_omissions`. Any assignment remains conditional on constant intrinsic loss. Its name appears in `possible_omissions`. The supplied model weights remain conditional. Revisit the field, add explicit scenarios and freeze a new prediction before seeking fresh evidence. The check cannot protect against a star missing from the input field or an incorrect instrument response.

The `host-forecast/2` snapshot contains the original study hash, model fits, scores and planned comparisons. The `challenge/2` report preserves it and adds a separate result for a revealed visit. Replay must reproduce the exact serialized forecast before the program opens the later data. Keep the original bytes and locked runtime. A saved `host-forecast/1` file is also checked by exact replay of its original fields before accessing the visit. The returned report marks `legacy_replay` and applies the current assignment checks. Previously exported HTML retains the original decisions. A modified plan or a numerical difference can invalidate replay. This detects accidental drift. It cannot prove when an investigator first saw the data. Keep a dated independent record for a prospective experiment.

### Further reading

The [TESS crowding guide](https://heasarc.gsfc.nasa.gov/docs/tess/UnderstandingCrowdingv2.html), [sector centroid comparisons](https://arxiv.org/abs/2310.15833), [TRICERATOPS](https://arxiv.org/abs/2002.00691) and [Kepler systematic false alarms](https://arxiv.org/abs/1901.00506) motivate separate treatment of dilution, position, population assumptions and detector reliability. This local experiment uses its own simplified scenario library.
