# What could this search have missed?

An injected transit can be visible in a light curve and still fail to reach review. Use `missing-light recovery` to try one eclipse at a time in a calibrated TESS pixel window. Follow the winning period, its likely source within the supplied scene and the first step where the intervention failed. Every run is a development experiment.

## Try the blended field

Run in the [locked environment](../README.md). Choose a new example directory and report name.

```sh
python examples/stellar_recovery.py ../recovery-example
missing-light recovery ../recovery-example/plan.json --html ../map.html --json > ../map.json
```

Open the HTML offline. Select **Target**, impact 0.2, period 0.4 days and radius ratio 0.12. Compare the same period at 0.28. Change **Count** from **Reviewed / all** to **Detected / all**. The deep signal can win a search and fail the assumed companion size screen. Select **Companion** to see how the same aperture treats a fainter source.

- Choose a cell by touch, pointer or keyboard. Arrows move between tested coordinates. Enter or Space selects. A dot marks an untested combination. A star beside a count flags too few trials for a rate.
- Choose a draw or a mark in the phase-ordered strip. Each step shows the number lost over the number entering that step across the full cell. The highlighted step belongs to this draw. Use **Inspect measurements** to check timing, depth, scores, image fits and review rank.
- **Find a recovery** stays on the same star. It first minimizes how many of period, radius ratio, impact and phase change, then prefers the same impact and paired phase, with logarithmic period and radius distances and a circular phase distance. Inspect changed coordinates before interpreting a contrast. **Return to miss** restores the selection. No recovery on this star means no example is offered.
- **Survey alerts** examines an independent set of supplied survey controls. The example uses artificial scores. It cannot calibrate this field.

Omit `--json` for stage counts. An invalid plan returns status 2. The HTML contains private measurements and results. Keep the original inputs, both outputs, environment and software revision together. Output paths for HTML must be new. Redirecting standard output is handled by your shell.

## Freeze a plan

Edit a copy of the example's `plan.json`. Use local trusted files. See the [pixel study](pixels.md) for clock, checksum, position, catalogue and unit requirements.

| Field | How it is used |
|---|---|
| `study` | Path relative to the plan. Supply a pixel study with a TESS stamp, pipeline mask and a scene. The window is five times the study duration, centred at its specified time. Here this selects a stretch of observations. Its centre never supplies a trial epoch. Extra masks constrain common usable frames. Leave them empty unless needed. |
| `seed` | Integer from zero to 2⁶³−1. Uniform phases start at the first usable midpoint. A common stream pairs the first n phases across cells. |
| `exposure_s` | Assumed rectangular integration in seconds, at least 0.01, at most 3600 and no longer than the nominal cadence. Verify this separately. |
| `inject_sigma` | Gaussian width in pixels, 0.1 to 4. The search uses the scene width independently. Verify the T-band zero point and the stellar positions. Both profiles use measured shifts. |
| `search` | Same period list, hours, score threshold and capacity contract as [controlled trials](trials.md). Declare the grid before inspecting results. Include realistic mismatches and aliases. |
| `queue` | Frozen scores at or above the cut for other vetted candidates on the same scale, up to 10,000. Each trial competes separately. An empty list assumes there are no competitors. |
| `slices` | Up to 32 unique star and impact pairs. Each gives a catalogue `star`, mean `density` in g/cm³ (0.05–50), supplied `activity_ppm` (0–1,000,000 or null for unknown), `impact` in stellar radii (0–2) and `cells`. Activity and T magnitude are descriptors. The observed noise stays fixed. Use the same activity definition across stars. |
| `cells` | Distinct [period in days, radius ratio, number of draws] triples. Periods 0.1–100, ratios 0.001–0.8 and 1–256 draws. Up to 16 values per axis and 4,096 draws in total. Large ratios probe false positives. |
| `survey` | Null for unknown, or a complete null experiment as below. |

Require at least 24 common usable frames with measured pointing and at least six complete pixels including the pipeline mask. Keep only pixels with finite data and positive finite errors throughout those frames. The original pixel study limits still apply. Additional ceilings bound the cached profiles, total pixel evaluations and period grid work. Split oversized studies and preserve the pairing seed. Never count repeated draws as new evidence.

## What the steps measure

1. **Geometry.** Use the [circular, uniform-disk orbit](trials.md) with negligible companion mass. Reject impossible inclinations and non-detached orbits. A valid inclination can miss the stellar disk.
2. **Coverage.** Integrate disk overlap using 31 midpoint samples across the part of each exposure between contacts, dividing by the full exposure length. Require two cycles with at least two affected samples each. No interpolation across missing frames.
3. **Original.** Check both original searches for an above-cut exact clock or half/double alias. Also test the forced contrast on corrected original flux. Withhold contaminated or unsupported clocks. This diagnostic uses truth only during scoring.
4. **Cleaning and search.** Subtract the occulted fraction times the host's predicted rate in each pixel. Integrate the Gaussian across pixel boundaries without redistributing light lost beyond the cutout. Sum the pipeline aperture. Search raw flux and residuals after projecting out a constant, time, both shifts and their quadratic terms. Drop constant and nearly dependent columns. Run the same blind box search on both, without injecting the answer into the grid. Mark a cleaning loss only when the raw clock passed and the corrected clock failed. Retained power is the fraction of squared injected aperture loss left after projection. A changed score also reflects changed noise. Other failures of the corrected clock count as search losses. Matching uses the [unwrapped timing rule](trials.md) within a quarter of the injected duration across supported cycles. An alias never earns exact recovery.
5. **Host.** At the winning corrected clock project the fitted box against the same nuisance terms. Its normalized negative contrast weights produce a difference image. Fit a nonnegative loss for each pointing-dependent stellar template. Weight pixels using the larger of propagated formal error and a robust residual floor. Require at least two testable templates, best signal to noise ≥5, difference of squared scores ≥9 and mean squared standardized residual ≤4. Withhold unresolved fits. Score the assigned star against the injected one. A missing source, incorrect pointing model or correlated pixels can defeat the test.
6. **Depth and repeat.** Require two dim cycles with at least two in-box measurements each. A fitted intrinsic loss more than three formal standard errors above 4% is too deep for a uniform disk occulted by a dark companion with radius ratio ≤0.2. Shallow binaries can pass. This is a compatibility screen.
7. **Review.** The candidate must fit the capacity together with all tied competitors ahead of or level with it. A tie across the boundary stays out.

The JSON format `recovery/1` records a plan fingerprint, observation fingerprints, controls, settings, per-cell and whole-study counts and one first outcome per draw ID within the plan. Each cell gives total review, exact detection before host checks and review conditional on passing geometry, coverage and the original screen. Rates use [95% Wilson intervals](https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm) for at least eight eligible draws in the chosen denominator. These describe random phase sampling on this window. Cells share noise and phases. The overall counts are bookkeeping only. A non-detection cannot rule out untested profiles, clocks or stars.

## Null survey contract

Supply `source` describing the null generator and grouping protocol, the matching `sector`, 1–16 increasing positive `thresholds`, a fixed roster of `searches` with unique `id` and `regime`, and 8–4096 independent full `replicas` with unique `id`. In every replica, `peaks` contains exactly one maximum per roster search. Each gives `search`, `score` and an `event` identifier. Use zero and a unique label for a search returning nothing. Use the same event ID for peaks caused by a common artifact, even across regimes.

For each threshold count both raw crossings and distinct events per replica. Report the mean count, sample standard deviation divided by the square root of the number of replicas and a Wilson interval for the probability of any alert. One replica is one sample. Zero empirical scatter can coexist with substantial uncertainty. Regime counts can overlap. Only the combined count deduplicates the entire sector. The estimate concerns the submitted searches at the supplied scoring stage, before any additional queue cap. It excludes secondary peaks and does not extrapolate to other populations. Independence, event labels and representative noise must be checked outside the tool.

## Scientific limits

[Kepler injection experiments](https://arxiv.org/abs/2010.04796) motivate working upstream of extraction. [LEO-Vetter](https://arxiv.org/html/2509.10619v1) discusses difficulties with inverted TESS light curves and scattered light. This experiment does not resimulate photon variance, the detector, changing surface brightness, upstream calibration, limb darkening or uncertainty in the stellar catalogue. Its Gaussian response is an approximation. Compare against alternative widths and measured conditions. Treat all examples as development controls and keep them outside blind evaluations.
