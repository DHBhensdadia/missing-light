# How much of the dip survived?

A running fit can follow a dip into the signal. Check both the depth and the period. A search can still find the right clock after losing a substantial fraction of the depth.

## Try the local workflow

Run in the checkout after [installation](../README.md). Choose unused output names. The generated HTML embeds the observation and source metadata. Keep it private. The commands leave the prepared table and any investigation history unchanged.

```sh
uv run --locked python examples/transit_trial.py demo
uv run --locked missing-light baseline inspect demo/north.json --method spline --window-hours 6 --gap-hours 0.5 --html north.html
uv run --locked missing-light trials prepare demo/trial.json --out study
uv run --locked missing-light baseline audit study --window-hours 6 --window-hours 12 --gap-hours 0.5
```

Open `north.html` locally. Step through flags near cadence 513. Compare **Intact** and **Positive mask** on the same scales. The bright excursion remains visible in both. Select in the overview or plot, or focus Time and step with the arrow keys. The upper trace shows the input column and local fit in input units. The lower trace shows the corrected flux in ppm. The readout gives the signed residual in input units.

For a [prepared observation](../README.md), supply all three clock values to enable **Protected**. Use the epoch in the table's TDB day offsets. The following clock illustrates the syntax on a simulated background. No transit has been injected into this table.

```sh
uv run --locked missing-light baseline inspect demo/north.json --window-hours 9 --gap-hours 0.5 --break-before 1000 --epoch 0.25 --period-days 1 --duration-hours 1.8 --html conditional.html
```

Repeat `--break-before` at known changes in pointing or instrument state. A break on a rejected row still separates the usable samples. The software has no independent pointing telemetry. Nonzero quality, missing times and missing flux exclude a row from fitting. The report retains those rows. Use `--json` for full precision, including rows without timestamps. Usable timestamps must be distinct. The input is the selected flux column, which may already have undergone upstream correction.

## Follow the fits

- **Intact** splits at gaps larger than the stated hours and manual boundaries. An edge means the full centred window would leave that segment. Fewer than five contributors or a nonpositive estimate leaves a missing fit. Each pass uses the original input. The residual is input minus baseline. Corrected ppm equals one million times (input divided by baseline minus one).
- **Positive mask** uses intact relative residuals centred by segment median. The scale is 1.4826 times their median absolute deviation with a floor of 1e-12. Exclude points reaching +5 scales and following samples at or above +2 from the fit. A solitary positive is a spike. A point at or below −5 without a neighbour at or below −2 gets an isolated negative flag and remains available. The omission readout removes only that flagged sample from the intact fit and measures the change at its own time. These are diagnostic flags. Coherent variability, tiny scatter and flares can all trigger them.
- **Protected** expands the fit mask by half a supplied duration on either side of every predicted centre. The period must exceed four durations. The displayed loss is the negative median corrected ppm over predicted samples supported in every fit. It is conditional on that clock. With no shared samples it is unavailable.

The window is the full time width. Median uses all contributing values. The default biweight is a single [Tukey location step](https://docs.astropy.org/en/stable/api/astropy.stats.biweight_location.html) with tuning constant 5 and a median fallback for zero MAD. Spline uses biweight anchors at segment ends and at the next sample after each third-window spacing. Piecewise cubic Hermite interpolation uses weighted harmonic slopes, zero at reversals and secants at the ends. Missing knots break interpolation. No method fits across segments. The fitting work limit is 40 million candidate sample visits per fit. Reduce the window or input size if needed. [Hippke et al.](https://arxiv.org/abs/1906.00966) motivate testing robust windows across transit durations. Check several widths on your own sampling.

## Compare on the same trials

Use a [development study](trials.md) with its local answer key. Repeat `--method` to select a subset. The default compares all three. Up to 24 distinct method and width combinations can run together. Add `--json` for the full audit. Each settings index corresponds to the same index under each comparison stage and in each target's results.

1. Verify the key commitment and the five participating curves. Compare the injected arm with the original, inverted, block and correlated controls. Morphology alternatives, twins and review capacity belong to the separate trial comparison. This audit measures search response before queue selection.
2. Search input, intact, positive and protected series on the same grid with the trial box search. Each arm gets its **own** positive-pass candidate. Only an above-threshold candidate gets a refit using its fitted epoch, period and grid duration. The protected result otherwise repeats the positive fit. Planted parameters enter scoring only.
3. Count exact clocks at the original threshold. Retain aliases separately in the target record. Exclude a host across the comparison for insufficient original support, any missing fit in a required arm, a veto in the original study, or a threshold match to the planted clock or alias in any original pass.
4. Compare exact recoveries strictly above the largest control score per setting and stage. Then compare control alerts at the largest common count of exact matches achievable without splitting ties across all stages and settings. Missing common support produces unavailable cuts. These cuts use the observed results. They cannot calibrate a survey false-alarm probability.

For example, the six-hour median on the second demonstration target keeps the period ranked first even as the intact fit retains about 94% of the injected depth. The protected pass returns close to 100%. On these two backgrounds, the protected fits also trigger four to seven of eight control alerts at the original threshold. Inspect control behaviour before adopting a configuration.

## Locate a change

For each stage subtract the injected output from the paired original output. On sampled injection support in cycles with at least two contributing samples, project that difference onto the input deficit by a least-squares scale through zero. The scale times 100 is retained percent. Values above 100 or below zero are possible. The depth scales the sampled peak. The centroid is the folded first moment of positive differences. Equivalent width in minutes is their sum divided by their peak, multiplied by the exposure time per supported cycle. These sample-based measures depend on gaps and cadence. They describe distortion within the injected support and cannot recover a physical contact duration.

Rank is one plus the number of stronger grid powers than the nearest period to the planted one. Unsupported ranks are null. `first_change` compares each pass to input. Any rank change counts. The default threshold for depth and width is 5% relative change and for timing is 5% of the planted duration. Use `--change-percent` to adjust it. Lost timing support is flagged.

Compare the full response with three delayed interventions. Freeze the original positive flags before adding the deficit and searching again. Then freeze both those flags and the original candidate mask before applying the fit. Finally add the deficit after correction as a unit-response check. Each uses the identical additive deficit on the normalized series. These comparisons help separate selection effects from fit absorption. Use independent data for validation before drawing population conclusions.
