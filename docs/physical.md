# How large could the transiting body be?

A shallow transit can come from a small body near the centre of a star or a larger one near its limb. The same radius ratio can also imply different physical radii on different stars. Use `physical` to test these explanations against a [prepared series](periodic.md). Use [measure](contacts.md) first to check contacts, timing and possible impostors.

## Run a controlled example

Use a new, private output directory. The self-contained report embeds photometry, times, source identifiers and stellar estimates.

```sh
uv run --offline --no-sync python examples/physical_trial.py ../geometry
uv run --offline --no-sync missing-light physical ../geometry/train.json \
  --clock 2457001 3.2 2.7 --origin fixed --assumptions ../geometry/hosts.json \
  --html ../geometry/geometry.html --json > ../geometry/fit.json
```

The simulation integrates equal-area samples on the companion disk. It injects radius ratio 0.09, impact parameter 0.43, scaled axis 9.14, quadratic coefficients 0.4 and 0.2, and host light fraction 0.8. The period is 3.2 days. Four complete visits have different integration lengths, slopes and times. Cycle 2 ends early.

1. In **Transit geometry**, select the atmosphere prior. The median radius ratio should be near 0.09. Compare the grazing path and its Δχ². Trace a point with the slider or tap the plot. The disk marker shows the position at mid-exposure. The model averages the blocked light throughout the exposure. The residual is the locally detrended observation minus the model.
2. Change the host from the solar analogue to the larger star. Both examples deliberately use identical dilution and intensity assumptions. The absolute radius goes from about 9.8 to 15.2 Earth radii. The latter solution disagrees with the circular density. Inspect **Radius & orbit** and **Eccentricity map** before interpreting the difference.
3. Open **Depth prediction**. It withholds cycle 4 from the shape fit. The bottom of the dialog reports separate diagnostics from the full fit. Inspect **Coverage by cycle** to find omitted visits. **Method & source** records provenance and assumptions.

## Use measured data

Supply the epoch in absolute JD TDB as decimal text, period in days and estimated first-to-last duration in hours. Specify `--origin fixed` for an independent clock, `searched` for a clock selected on these data or `unknown` (default). The clock remains fixed. Search-selection effects are outside the intervals. Use a period of 0.05–1,000 days longer than four trial durations, duration 0.01–240 h, up to 128 predicted cycles, 32 supported visits and 6,000 window samples. The [prepared input limits](periodic.md) also apply. The search specification identifies the series. Its detection bounds do not truncate this physical grid.

Omit `--assumptions` to fit only a broad limb law under unit light fraction. No host radius is inferred. To test alternatives use one to four named scenarios. Copy the generated `hosts.json` and `stars.json` as a starting point.

```json
{
  "target": "Simulated star",
  "band": "Synthetic",
  "state": "auto",
  "albedos": [0, 0.3, 0.7],
  "hosts": [
    {
      "name": "Solar analogue",
      "fraction": 0.8,
      "star": {"file": "stars.json", "tic": 1, "solution": "Solar analogue"},
      "limb": {
        "band": "Synthetic",
        "reference": "Injected law",
        "q1": [0.36, 0.025],
        "q2": [0.333333, 0.03]
      }
    }
  ]
}
```

- Match the observed target exactly. Use one passband throughout. The caller must verify the host association, band and atmospheric predictions against the observation. A neighbouring TIC can be intentional. Host scenarios are separate hypotheses with no relative odds.
- The host fraction is fixed within a run and across visits. Bracket uncertain fractions with separate scenarios. A non-unit fraction requires uncorrected aperture flux. Automatic handling recognizes SAP and PDCSAP. For other columns specify `aperture`, `corrected` or `unknown`. [TESS PDCSAP](https://heasarc.gsfc.nasa.gov/docs/tess/UnderstandingCrowdingv2.html) already includes a crowding correction.
- Set `star` or `limb` to null when unavailable. A star selects a local [stellar solution](survey.md) relative to the assumptions file. The TIC and solution must exist. Radius, mass, density and luminosity use solar units. Treat the supplied minus and plus errors as one-sigma scales on opposite sides of the centre. Missing uncertainties withhold the corresponding quantity. Explicit zero errors fix it.
- A limb prior needs an exact passband match and a source. Give each q as [centre, standard deviation] in [0,1] with positive width from 0.0001 to 1. For quadratic coefficients u₁ and u₂, q₁ = (u₁ + u₂)² and q₂ = u₁ / [2(u₁ + u₂)]. The broad law samples the [physical quadratic triangle](https://arxiv.org/pdf/1308.0009) with uniform q. The alternative uses independent truncated normal q distributions. Both use 5 × 5 equal-probability midpoint nodes. Treat the comparison as a sensitivity check. Atmosphere tables can have correlated errors.
- Give one to eight distinct Bond albedos between zero and one. They are scenarios without assigned probabilities.

## How to read the fit

**Support and timing.** Use uninterrupted windows within ±1.5 trial durations and require three baseline exposures wholly outside ±0.9 durations on each side, two midpoints per half transit and exposures no longer than a third of the trial duration. Quality flags, masks, sector edges and large gaps stay in force. Fit and divide out a local linear baseline. Inflate errors for excess baseline noise and positive lag-one correlation. Align each supported visit on a 65-point grid within ±0.16 durations using a reference profile (k 0.08, b 0.5, q₁ = q₂ = 0.4). Keep the clock at weak or boundary peaks. This alignment is conditional and does not propagate timing errors. Return to the contact measurements for timing analysis.

**Occultation.** For a dark spherical companion the sky separation satisfies z² = b² + [(a/R★)² − b²] sin²(2πt/P). Invert the first contact z = 1 + k for the circular scaled axis. Integrate the blocked area and its first two μ moments over stellar annuli with μ the cosine of the emergent angle. Fully occulted rings use closed integrals, partial rings use 16 cosine-mapped Gauss nodes. Integrate the piecewise linear profile on 768 intervals per half transit over each actual exposure. See [transit geometry](https://arxiv.org/pdf/1001.2010), [annular integration](https://arxiv.org/pdf/1507.08285) and [finite integrations](https://arxiv.org/pdf/1004.3741).

**Fit and uncertainty.** Project out an additional local offset and slope by weighted least squares for each trial. The grid is uniform in log k from 0.003 to 0.45, normalized impact b/(1+k) from 0 to 1 and duration from 70% to 130% of trial. The 20 × 16 × 8 starting cells cluster toward grazing via a sine transform. Seven local subdivisions preserve cell volume and reserve candidates for different path families. Weight by the transform Jacobian, prior volume and exp(−Δχ²/2). Report 16th, 50th and 84th percentiles from 4,096 deterministic seeded draws. The path selector shows individual fits. The headline and stellar results combine paths. Full crossings have b ≤ 1 − k. Central is a subset with b < 0.35. The nine-unit comparison is a diagnostic. A gain below 36 relative to a line withholds that fit. Neither threshold gives a calibrated false-alarm rate.

Check for unresolved paths, limits, structured residuals, concentrated grid weights and depth offsets. The prior flag marks a median shift over half the broad central width or narrowing to below 60% of that width. Coarse cells can miss narrow modes. Correlated noise, limb model error, timing, dilution and stellar covariance can dominate. This bounded analysis cannot support arbitrarily high precision.

**Depth prediction.** Refit geometry on all but the final complete event when at least three are available. For each visit solve its own linear depth multiplier against that training template. Compare a constant training mean with a random-effects alternative that adds the nonnegative excess sample variance beyond the mean measurement variance. Predictions include measurement and mean uncertainty. Larger Gaussian log predictive score is better on the held-out amplitude. Baseline and timing still use each visit's data. One prediction cannot establish variability.

## Stellar and orbital interpretation

- Propagate independent, positive stellar draws using half the probability on each side before truncation. Multiply k by stellar radius using [IAU nominal factors](https://arxiv.org/pdf/1510.07674) and equatorial Earth radii. Neglect companion mass. Kepler's law gives a³ = GM★P²/(4π²) separately from the fitted circular axis A = a/R★. The circular inclination is arccos(b/A), and the implied density is 3πA³/(GP²). Compare with stellar mass and radius, falling back to reported density. A central 95% speed interval excluding unity flags disagreement. Recheck the host, flux correction and stellar solution.
- The experimental [photoeccentric diagnostic](https://arxiv.org/pdf/1203.5537) uses g = (ρcircular/ρstellar)^(1/3) ≈ (1 + e sin ω)/√(1 − e²). Compare each 0.025 step through e = 0.9 and 5° planet periastron angles against the central 95% speed range. Keep rows where at least 90% of draws are detached, periastron is at least three stellar radii, b divided by scaled periastron is below 0.3 and duration is under a tenth of a period. A cell is compatible, excluded or outside this approximation. Compare discrete compatibility weights for flat e and exp(−e/0.15), uniform angles and [orientation selection](https://arxiv.org/pdf/1408.1393). These means describe prior sensitivity. They are not fitted eccentricities.
- Require at least 95% detached circular draws for geometry and energy, and condition those quantities on detachment. For isotropic orientations the any-contact probability at conjunction is (1+k)R★/a × (1+e sin ω)/(1−e²). The main result uses e = 0. A transiting-only trial needs one geometric weight. An isotropic trial already samples orientation and keeps unit weight. Instrument recovery is separate.
- Circular irradiation in Earth units is L★/a² in solar luminosities and au. The equilibrium temperature for full redistribution is [F(1−albedo)/(4σ)]^(1/4) with F in W/m². Atmospheric heating, heat sources and surface conditions remain unknown.

`--json` emits `physical/1`. Retain the input fingerprints, clock, cycle audit, per-host fits, intervals, path diagnostics, prediction and orbit together. An unsupported signal produces a valid report with empty fits. Invalid input or an existing report destination exits with code 2. Reports are local scientific evidence and do not establish the host or confirm a planet.
