# How many planets could this survey have seen?

`missing-light population` estimates planets per star, checks a dip in a radius distribution and compares extra observing seasons. The population estimates and radius checks are experimental. A forecast counts simulated threshold crossings on a supplied set of systems. It makes no claim about real discoveries.

## Follow two artificial dips

In the [locked environment](../README.md), choose new paths for both directories.

```sh
python -I examples/population_trial.py ../population-example
missing-light population ../population-example/study.json ../population-example/results --json
```

Open `results/report.html` offline. The input, HTML and `result.json` include private candidate information. Keep them together with the software revision and environment. The receipt gives the result digest. The result includes the original plan and the input digest. Invalid studies return status 2.

1. Start with **Cool dwarfs** at 3–7 days. Switch **Measure** between allocated detections, effective stars and planets per 100 stars. The middle radius bin loses sensitivity. Arrow keys move on the field. Select a sample below it to hold both coordinates fixed. The parent mixture combines the two populations using their eligible star counts.
2. Open **Radii**. Compare the selected group's corrected profile to the same size range around the other stars. The diamond marks the preset test bin. The forward experiment asks how often a smooth population produces at least this much apparent contrast. Selection alone can mimic the cool-star dip. Under the other two error assumptions the simulated dip is much less common. For **Solar analogues** the corrected dip remains. Check the planted rates in `truth.json`. Try **All periods** to sum complete bins.
3. In **Seasons**, inspect the current windows and two additions of equal elapsed observing time. One changes cadence, duty and the spacing between visits. Select **Lost visit** to check zero gain. Use **Cohort** to see which periods benefit. The two live visits give overlapping intervals. A small difference between medians is weak evidence for picking a schedule.
4. Use **Sample, calibration and receipt** to check assumptions and out-of-grid counts. Display choices apply across views. Reset keeps the display preference.

Values in brackets are the 2.5 and 97.5 percentiles around a median. The screen rounds values, including bin labels. Use the JSON for exact coordinates and all summaries.

## Build a survey

Copy the example. Supply exactly the fields shown in this UTF-8 JSON file (up to 8 MiB). Use `format` of `population/1`, `kind` of `simulation` or `observation`, a printable `title`, a 32-bit unsigned `seed` and 256–4096 `draws`. Preserve the input order for repeat runs. NumPy streams separate assignment, calibration, count uncertainty, controls and calendar simulations. Pin the environment for exact replay.

- Record the target selection and exclusions in `selection`, the joint injection experiment in `calibration` and the origin of genuine-planet probabilities in `reliability`. Reference versioned local records. The program cannot verify that these populations, cuts, host alternatives or surveys match.
- `period_days` and `radius_earth` are increasing edges, lower inclusive and upper exclusive. Choose 1–12 period bins in 0.3–3000 days and 3–12 radius bins in 0.1–30 Earth radii. Adjacent edges increase by at least 0.1%. Set `gap_index` to the zero-based interior radius bin **before** examining the data.
- Supply 1–12 mutually exclusive `groups`. Each `name` identifies a stellar stratum. Give the positive number `eligible` and the subset `searched`, **including stars with no detections**. Sampling must be representative within each group. Split by survey sensitivity as necessary. An unsurveyed group cannot be inferred.
- `mass_sun` and `radius_sun` are representative medians in solar units. `mass_log_sd` and `radius_log_sd` are independent uncertainties in natural log units. Set to zero for exact values. Within a survey draw the stellar scale is shared by the group, including its inferred planet radii. This models a common uncertainty, and does not resolve a broad stellar distribution. Orbits must be detached, circular, and smaller in planet radius than stellar radius.
- Each group's `recovery` is a flat list in period order with radius varying fastest. Each cell holds `[accepted, injected]` or `null` for unknown. Measure joint search and review success including actual observing windows and all cuts, averaged for this star sample and bin. With `conditioning` of `given_transit`, draw transiting configurations including grazing chords and weight by transit geometry here. With `isotropic`, the injections already include random orientations and geometric misses. Geometry is then displayed for reference only. Never apply a second window, vetting, or geometric weight. A [single-field recovery experiment](recovery.md) by itself cannot supply a survey calibration.
- Each `candidates` entry needs a unique `id`, a fixed `period_days`, externally calibrated `reliability` in [0, 1] and 1–8 mutually exclusive `hosts` conditional on a genuine planet. Put the reported host first. Give each alternative a `group`, positive `probability` summing to one across alternatives, nominal `radius_earth` under that host and `error_log_sd` additional radius scatter excluding the shared stellar scale. Use a single record per signal. Resolve duplicates and aliases first. Rank scores are unsuitable as probabilities.
- Group-level `error_log_sd`, `wrong_host` (fraction) and `radius_factor` (positive multiplier) belong only to the smooth forward experiment. Choose these from independent knowledge or vary them as sensitivity assumptions. This simple multiplier models a radius mistake within a group. Cross-group reassignment is available in the candidate analysis.
- Set `forecast` to `null` to omit calendar experiments. The grid times groups times draws must fit one million elements. Candidate count is limited to 30,000 and 12 million candidate draws.

## Interpret a cell

A draw accepts each candidate with its reliability once, chooses one host and scatters the inferred radius in log space. An assignment outside the grid is recorded separately and never redistributed. The primary and host-mixture columns are expected counts before radius scatter. Detections in unsupported cells remain visible.

For a log-uniform population within a cell the circular probability of any contact is the cell average of `(Rstar + Rp) / a`. We integrate the radius and period factors analytically using Kepler's law and nominal solar and Earth constants. We assume conditional recovery is constant across the cell or already averaged for the appropriate injection distribution. For k acceptances in t injections draw a recovery fraction from Beta(k + ½, t − k + ½). Multiply by searched stars and, only for transit-conditioned injections, by that draw's geometry. This gives the effective star count E.

For n allocated detections draw a rate from Gamma(shape n + ½, scale 1/E), a conditional Poisson calculation with Jeffreys prior. The JSON unit is **planets per star in this bin**, with no one-planet cap. Mixtures weight the draws by eligible star shares. Empty supported cells retain uncertainty. Missing calibration, zero recoveries or fewer than 20 injections withhold a rate and any dependent mixture or sum. Twenty trials are a minimum reporting convention. Very few recoveries still produce unstable tails.

The intervals combine these conditional draws. They rely on the supplied host and reliability probabilities and independent injection counts. They do not account for shared calibration errors across cells, competing planets, period uncertainty, eccentricity, selection within a stratum or an unknown population outside the grid. Scattering measured sizes does not deconvolve a steep underlying distribution. Check alternate priors and binning before interpreting sparse bins.

## Check the shape

Divide each rate by its natural-log radius width. Sum complete period slices draw by draw. Let C denote the central density and S the mean of the neighbouring densities. The contrast is `(S − C) / (S + C)`. Zero means level shoulders, positive means a deficit. Require at least 30 mean allocated objects in the triple per contributing stratum and calibrated bins for a corrected contrast.

The control starts flat per unit log radius inside one period slice. It folds through measured sensitivity, then adds lognormal measurement scatter and then a mixture of correct and shifted host sizes. It integrates each migration probability over log radius. Each step conditions on the rounded total of reliability-weighted in-grid primary detections. A multinomial draw redistributes that total among apparent bins. Compare its contrast to the **primary** weighted contrast before correction. Uncertain selection enters each trial. The check requires a calibrated slice, at least 30 primary weighted detections in the triple and a defined contrast in at least 95% of trials.

The displayed tail fraction depends on this particular smooth model and measurement scenario. Zero simulated matches only describes this finite run. This is a sensitivity experiment without a fitted population slope, a calibrated significance test or a correction for scanning many bins.

## Replay a season

Use a separate, explicitly synthetic `forecast.cohort`. Give each row a stellar `group`, a `count` of systems with one planet each, fixed `period_days`, `radius_earth` and an `activity_ppm` noise floor per distinct transit. Each trial resamples stellar properties for each system, a uniform phase and an isotropic inclination. Current and extended schedules share these same realizations. There is no automatic scaling from the inferred occurrence.

Supply `current` blocks and 1–6 named `extensions`, each with `blocks` after the current observations. Within a schedule use ordered, disjoint blocks on one relative day clock. Each block has `start`, `end`, `cadence_min`, `exposure_min`, independent frame survival probability `duty` and per-exposure `white_ppm`. Only complete cadence slots count. Centre each integration inside its slot. Use separate blocks for known gaps.

The simulator uses a first-to-last contact box at the peak uniform-disc overlap depth. Each retained frame contributes the squared fraction inside transit divided by white variance. Sum this information W per orbital epoch across blocks, then use `W / (1 + W × activity_ppm²)`. Multiply the summed information by squared depth in ppm to get squared S/N. Require both `min_events` distinct sampled transits and the `snr` threshold. Each extension retains earlier detections. The columns in `forecast.paired_counts` are transiting, current and one **increment** per extension. Add each increment to its own current count before taking quantiles.

Limit to 256 cohort rows, 4 million system draws, 32 blocks per schedule and 150 million potential epoch slots including boundary allowances. This is an expected-S/N screen. Real ingress, limb darkening, evolving activity, correlated outages, search aliases and vetting can change the returns.

## Further reading

The survey design draws on [TESS occurrence around nearby M dwarfs](https://arxiv.org/abs/2302.04242) and [catalogue reliability](https://arxiv.org/abs/2006.15719). See [TESS crowding](https://heasarc.gsfc.nasa.gov/docs/tess/UnderstandingCrowdingv2.html) for the origin of some radius errors and [TESS yield simulations](https://arxiv.org/abs/2202.03656) for a mission-scale treatment.
