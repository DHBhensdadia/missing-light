# What can a search result establish?

A recovered period, a plausible source and a well-calibrated probability are different claims. The local experiment below measures a search. The [aperture comparison](challenge.md) tests a source hypothesis at a supplied clock. Neither can determine the physical cause on its own.

## Repeat a controlled search

Run from a checkout with the [locked environment](../README.md). These developer scripts use only synthetic observations. Keep the working directories outside the checkout and choose new paths. The following example uses a POSIX shell.

```sh
python -m scripts.science generate ../curves
receipt=$(python -m scripts.science predict ../curves/projected ../peaks.json --workers 2)
printf '%s\n' "$receipt"
python -m scripts.science score ../curves ../peaks.json "$receipt" ../audit.json
```

The first step creates the projected observations, a manifest and a separate answer ledger. Each projected file contains only day offsets, relative flux in ppm, uncertainty in ppm and integration duration in days. The manifest commits to the files and ledger. The second step reads only the projection and writes one result per observation, including empty answers. Record the printed digest before opening the ledger. Scoring checks the supplied digest, manifest, observations, answers and complete membership. These checks detect accidental changes. They cannot certify who saw the answers or when.

For independent evaluation give only `projected` to the search operator, preserve the original files, and have a separate custodian retain the answers and record the submitted digest. Preserve the exact revision, environment and analysis choices. The public generator and its fixed seeds make this a reproducible development check. Use independent generators and systems for claims about generalization.

### Interpretation

The default experiment uses seed 918451 and 24 independent systems per regime. Each has a matched original curve with the same sampling and noise. Use `--repeats` from 1 to 50 and `--seed` to generate another study. The simulator integrates uniform-disc occultation across 25 exposure slices using a companion-area quadrature independent of the search models. It includes marginal transits, correlated noise, missed coverage and multiple signals. A solar twin and circular orbits limit the interpretation.

The [Astropy box search](https://docs.astropy.org/en/stable/timeseries/bls.html) and the [integrated templates](templates.md) use a common period grid spanning 1.4–3.5 days, trial durations of 1.5, 2.5 and 3.5 hours and one strongest positive peak each. The template search refines its peak between grid points. This is a comparison of two specific procedures. It does not exercise the separate multiple-planet subtraction workflow.

In `audit.json`, read each regime separately.

- `*_fixed` reviews scores of at least seven. `*_budget` reviews at most one quarter of curves in that regime, deferring the entire boundary tie if necessary. Compare actual review counts as well as recoveries. A budget can include noise.
- Compare unwrapped events across the entire span. Every compared centre must be within a quarter duration, with at least two centres. Count half and double periods separately. Exact matches take precedence over aliases. Among equal kinds prefer the smallest combined endpoint residual. Ties are ambiguous. A compatible accepted peak on the original curve prevents credit for the intervention.
- `signals` counts all injections, including unseen transits and companions. `exact_groups` counts systems with an exact recovery. `original_alerts` tracks the control burden separately. The 95% Wilson ranges use independent systems as units. Comparing two procedures on the same systems requires paired analysis.
- `conditional_depth` asks whether the fitted amplitude plus or minus 1.96 nominal standard errors covers the injected instantaneous peak depth among exact recoveries. `joint_depth_groups` also counts missed systems against success. This deliberately tests a tempting interpretation. Model shape, exposure integration and selection can make the fitted coefficient a poor proxy for peak depth.

### Reference outcomes

One default run with Python 3.14, NumPy 2.5.5 and Astropy 8.0.3 gave the following fixed-cut results. Treat the small counts as diagnostics.

| Regime | Box exact / injected | Template exact / injected | Box / template alerts on 24 originals |
|---|---:|---:|---:|
| Clear | 24 / 24 | 24 / 24 | 0 / 0 |
| Marginal | 6 / 24 | 7 / 24 | 0 / 0 |
| Correlated | 24 / 24 | 24 / 24 | 20 / 19 |
| Interrupted | 5 / 24 | 8 / 24 | 0 / 0 |
| Multiple | 23 / 48 | 24 / 48 | 0 / 0 |

Even on the clear signals, nominal depth bands covered 14 of 24 box estimates and 13 of 24 template estimates. Do not quote those bands as calibrated physical depth intervals. A high nominal score can be common in the correlated controls. Use [whole-search null trials and fit diagnostics](reliability.md) with a defensible noise family. Keep unresolved alerts, skipped observations and missed injections in their denominators. A real unlisted star has unknown status.

For a separate scientific cross-check, the tests enumerate all feasible assignments on small competing graphs and compare the full set of tied optima against the product matcher. The host regression tests also exercise plausible omitted stars, old forecast integrity and a case where too little light rules out an alternative.
