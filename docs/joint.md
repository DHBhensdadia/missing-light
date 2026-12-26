# Can these observations share an orbit?

Two transits 800 days apart could be separated by 199, 200 or 201 revolutions. At which of those periods does the star move as predicted? Use `missing-light joint` to compare measured fluxes and stellar radial velocities. Inspect spectroscopic warnings, test contrast limits and see what assumptions support a conditional mass.

## Reproduce a comparison

From a [configured checkout](../README.md), choose a new private folder. The generator uses independent numerical ring sums and simulated instruments. No network or catalogue is required after installation.

```sh
work=../joint-study
uv run --locked python examples/joint_trial.py "$work"
for case in gap combined sparse colour eccentric
do
  uv run --locked missing-light joint "$work/$case.json" "$work/$case" --json
done
```

Open each **report.html** offline. The adjacent **result.json** stores the input plan, digests, retained measurements, discrete alternatives, diagnostic thresholds through their flags, fit parameters and covariance when supported. The receipt includes the SHA-256 of the result. Keep the report private alongside the original observations. Each run needs a new output directory.

1. **Orbits** in `gap` shows three nearly indistinguishable periods. In `combined`, select each solution. The same velocity samples move to different orbital phases. Only the 200-cycle solution recovers the simulated four-day orbit and approximately 62 m/s semi-amplitude.
2. **Passbands** compares two diluted transits. Their fitted losses differ by about 2,000 ppm, yet their depth scales agree after accounting for host light, limb darkening and exposure. Compare `colour`, where the generator changes the radius ratio in one filter. Inspect residuals with the slider or arrow keys.
3. **Velocities** separates the instruments and shows the change when activity is omitted. In `sparse`, two points per instrument leave the orbit poorly sampled. A small measured excursion cannot clear an unseen phase.
4. **Imaging** shows two measured radial intervals. Select **Gap**. Its companion remains possible despite nearby sensitivity. Compare **Faint**, which supplies too little light to explain the declared loss in this two-source model.
5. **Physics** in `combined` gives about 153 Earth masses and 0.85 g/cm³ under the supplied assumptions. Alternatives and unsupported fits withhold derived quantities. In `eccentric` the circular injection is compared with a second, fixed eccentric orbit.

## Prepare a study

Use the generated [example](../examples/joint_trial.py) as the exact schema. The analysis fits one detached orbit, a dark occulting disk and a spherical host with a quadratic intensity profile. Each observation is assumed independent of other visits or instruments after accounting for its own noise model. Supply calibrated, barycentric, out-of-transit velocities, checked transit windows and independently characterized stellar inputs. The command does no extraction from detector images or spectra.

| Field in `joint/1` | Meaning |
|---|---|
| `target`, `kind`, `clock` | One matched source, `simulation` or `observation`, and `BJD_TDB`. Supply decimal strings for full dates. Verify time standards, positions, proper motion, cross-identifications and exposure midpoint conventions upstream. |
| `period_days`, `tolerance_min` | Increasing period limits and a positive tolerance around each approximate conjunction. Keep the tolerance below a fifth of the shortest period. Bound the search from independent information. |
| `initial` | Initial `radius_ratio`, `impact` at conjunction and `scaled_axis` in stellar radii. Use an earlier [transit fit](physical.md) or an independently justified starting geometry. These are starting points. |
| `orbits` | Up to 12 pairs of eccentricity and **planet** argument of periastron in degrees. Use `[0,0]` for circular. Eccentricity is limited to 0.65. Test physically plausible alternatives explicitly. |
| `star` | Null or supplied `spectral_type`, `source`, boolean `host_verified`, `mass_sun`, `radius_sun` and absolute standard deviations `mass_sigma`, `radius_sigma`. Set `logg` to null or a measured base-10 surface gravity in cgs and error as a pair. Only assert host identity with separate evidence. |
| `binary_span_ms` | User-chosen threshold for flagging a large velocity span in **m/s**. It is a screening threshold, independent of the stellar classification. |
| `visits`, `instruments`, `imaging` | Photometric windows, spectrographs (empty array if absent), and a contrast study or null. The report preserves missing evidence. |

### Visits and clocks

Provide 2–12 chronological visits covering at least two distinct conjunctions. Each visit needs a distinct `id`, `mission`, `band`, matched `target`, confirmed `clock` and approximate `bjd_tdb`. Simultaneous filters can share a cycle. All times refer to the source. The internal reference is true longitude 90°. For inclined eccentric orbits this can differ slightly from minimum sky separation.

- A `selection` gives a [prepared table](ingestion.md) path relative to the study, `mask` of cadence IDs and `limits_min` around that visit's stated centre. Use 12–600 retained integrations per visit and at most 3,000 in all. Keep each window within half the minimum period including tolerance. Untimed, missing, flagged and masked samples are omitted. Reused source and cadence pairs are refused. Distinct IDs cannot guarantee independence.
- Supply `limb_q` as two fixed coefficients in [Kipping's quadratic parameterization](https://arxiv.org/abs/1308.0009) for that filter. `share` is the fraction of the aperture light supplied by the host. A positive `share_sigma` allows a fitted fraction with a Gaussian constraint bounded to [0,1]. Zero fixes it. Rerun with alternate profiles and dilution estimates. The table identity alone cannot verify a filter.
- Use `exposure_s`, independent scatter `white_ppm`, exponential amplitude `red_ppm` and correlation time `decay_min`. Each visit has its own covariance, free level and linear trend. The ordinate is referenced to the visit median. Include baseline on both sides. Correlated stellar variability can still bias the comparison.

For span *D* and tolerance *t*, the code tests integers from ceil((D − 2t) / maximum period) through floor((D + 2t) / minimum period). Intermediate epochs must be compatible with the nearest cycle within the combined tolerance. The search allows at most 32 count and shape combinations. Inspect skipped counts. A clock that changes over the gap can invalidate this assumption.

The fitter refines both endpoint corrections, radius ratio, impact and scaled axis together on the full photometric and velocity residuals. Two starting chords, damped least squares and a finite-difference Jacobian provide a local comparison. Kepler's equation sets the common orbital position. The model integrates the limb-darkened overlap using 5 exposure nodes, or 11 for integrations over five minutes. Fitted fractions, trends, offsets and activity slopes are profiled at each step. Compare Δχ² only within the same study. Nearby minima, wrong cycle bounds, uncertain eccentricity or underestimated systematics can invalidate the ranking. The search does not compute posterior probabilities.

**Depth scale** refits a multiplicative depth independently at the selected geometry, relative to the model at the supplied host fraction. Its error includes the supplied dilution uncertainty. Within-band scatter can inflate the pooled error. Pairwise differences at three conditional standard errors flag tension. Multiple comparisons, starspots and incorrect profiles limit interpretation. A shared colour signature does not identify a host.

### Velocities and spectra

Each instrument supplies `name`, `source`, matched `target` and `clock`, independent `jitter_ms`, a named `proxy` or null, and `observations`. Each measurement requires a unique `id`, decimal `bjd_tdb`, `velocity_ms` (positive receding), `sigma_ms`, `activity` in the proxy's native units or null, and `lines` set to `single`, `double` or `uncertain`. Use a consistent proxy definition per instrument. Extra jitter is supplied, added in quadrature and held fixed. Inspect the consequences of changing it.

The stellar reflex model is K[cos(f + ω) + e cos(ω)], with true anomaly *f*. A linear solve projects out each instrument's offset and optional centred activity proxy. The reported model constrains K to be non-negative. The signed coefficient and the fit omitting activity are diagnostics. The retained information compares the weighted orbital signal after projection with the signal after removing one global offset. A phase or activity pattern specific to a single instrument can mimic an orbit.

The span compares single-line extrema **within** an instrument. A span above the nominated threshold and at least five combined errors triggers review. Double and uncertain lines are flagged and excluded. Spectroscopic gravity is compared to that predicted from the stellar inputs. This comparison ignores possible shared calibration. Each clue requires investigation. No binary can be ruled out by a quiet or poorly sampled spectrum.

### Imaging non-detections

Provide `source`, `target`, `band`, measured `segments`, `completeness`, `signal_band`, `depth_ppm` and weighted `trials`. List disjoint segments in order, each containing at least two increasing [arcseconds, limiting magnitude difference] pairs. Put gaps between segments. Each trial gives `name`, `arcsec` at the imaging epoch, `weight` and a `contrasts` map of companion minus primary magnitudes per known band.

The limit is interpolated only within each measured segment. Brightness at or above this threshold reduces weight by the supplied completeness fraction. Missing colours, unobserved radii and fainter companions keep their weight. Separately, the maximum loss for total eclipse of the companion is 1 / (1 + 10^(0.4 Δmag)) of the two-source light in the signal band. This assumes equal aperture throughput. Supply only plausible trial weights and contrasts. These weights have no effect on the likelihood fit or the independent host declaration.

## When physical estimates are withheld

The code solves the full single-lined binary mass function with the fitted inclination and period. It combines radius ratio and stellar radius, then computes mean density. Linear propagation includes the local fit covariance, the sensitivity of K to orbit parameters, remaining Doppler error and independent stellar errors. Covariance order in the orbit record is first and last timing adjustments in minutes, radius ratio, conjunction impact, then scaled axis. The derived covariance follows mass in Earth masses, radius in Earth radii and density in g/cm³. Errors are local standard deviations conditional on the adopted model.

Review the flags before using any number. The conservative checks include the following.

- Unsettled or weakly determined geometry, grazing chords, clock boundaries, poor baseline or depth support, incompatible bands, residual tension, incomplete searches or a competitor within Δχ² 9.
- Fewer than eight usable velocities or five residual degrees of freedom, phase gap above 0.34, insufficient velocity range in orbital shape, an in-transit spectrum, less than 15% orbital information retained, unidentified activity or K below five standard errors.
- Line or velocity warnings, missing host identification, a four-error discrepancy in gravity or orbital scale, or derived fractional errors above 50%.

These thresholds are diagnostic choices. A finite orbit grid, fixed limb laws, linear activity terms and local propagation cannot establish a planet, robust population rates or a unique dynamical model. Compare alternative inputs and seek independent measurements before scientific use.
