# Review a survey release

Start with one nominated periodic signal per independent system, including weak and empty controls. The tool evaluates the supplied population. A sample drawn from interesting targets answers a different question from a representative survey.

## A working example

Run from a [configured checkout](../README.md). Choose a fresh directory. All inputs in this example are synthetic.

```sh
uv run --locked python examples/release_trial.py field
uv run --locked missing-light survey assess field/current.json --gate 7 --budget 80 --audit 80 --seed 2901 --html field/selective.html
uv run --locked missing-light survey assess field/current.json --gate 7 --budget 80 --audit 80 --seed 2901 --benchmark --against field/previous.json --html field/changes.html
```

Open the HTML files locally. They contain measurements and identifiers. Keep them with the study. Use `--json` for the complete data including the score order, all thresholds, source hashes, fit results, audit IDs, individual changes and calibration bins. The HTML output must be a new file.

1. In **Workload**, change the maximum number of reviews. Select **Inspect misses** to see labelled positives outside the resulting list. The instrument and sample limit how far you can generalize.
2. Switch to **Uniform** in the benchmark and compare at the same capacity. The sample can return zero even when a complete search finds high scores among rejected systems.
3. In **Signals**, choose **Synchronized**. Six injected electronic steps share one detector cadence. Compare T0210 in **Novelty order**. Its shape resembles the flagged group but its clock differs. Inspect T0220 for an oscillatory injection. Use the bin slider for the old and new values.
4. In **Releases**, open the affected systems. T0250 changes both observations and stellar solution. Inspect the one-change rows and both sets of inputs. Compare with T0281, T0282 and T0283 for host, human and label changes. Run the benchmark again with `field/mixture.json` as the current file to isolate the population change.

The [generator](../examples/release_trial.py) takes one path, writes new files exclusively and uses a fixed seed. It mixes Gaussian noise, offset dips, missing bins, contaminating steps and outliers. Its artificial external forecasts are drawn conditionally on the simulated class to exercise reliability diagnostics. They never enter the screening or ranking methods. None of these rates establish survey performance.

## What is measured

**Fast gate.** Use the central seven median loss bins and the eight bins in each flank strictly beyond ±0.7 durations. Each region needs three measured bins. Subtract the equally weighted mean of the two flanks from the core mean. Divide by the supplied bin noise times `sqrt(1/core_count + 1/(4*left_count) + 1/(4*right_count))`. Exposures longer than the stated duration are unsupported. The fast cut is inclusive.

**Deep score.** Profile a level and linear slope, then project the residual on each exposure-integrated [disk template](../src/missing_light/transit_kernel.py) after removing that same baseline. Keep a nonnegative amplitude. Search three duration factors (0.75, 1, 1.25) and five offsets (−0.2 to +0.2 durations). The central method tests impact parameter 0.25. Flexible adds 0.9. Select the largest reduction in squared error. Divide the fitted depth by the conditional error, inflating the input noise to at least the residual RMS with three fitted coefficients. The score has no correction for template trials, correlated noise, bin averaging or the earlier candidate search. It is neither a probability nor a validated detection significance. The supplied period is never optimized.

**Work saved and missed signals.** Selective mode fits only fast passes and a simple random sample of rejects without replacement from sorted IDs. Fix the seed and requested size before reading outcomes. Audit cases remain outside the selective list. An audit larger than the rejected population becomes a census. The reported estimate multiplies the sample high-score fraction by the reject count. The exact 95% range inverts both hypergeometric tails at 0.025. With no sample it spans the entire possible count. A high score means meeting the release's declared deep threshold. Known positives rejected at the fast gate and unsupported positives are counted separately.

The uniform benchmark actually repeats the fits on every supported profile. It checks that the selected fits agree exactly and reports measured high rejects. The number of fits avoided describes the selective run alone and includes the cost of the sampled fits. Wall times include screen and fitting work for selective mode and only fitting work for uniform mode. They exclude common loading, novelty grouping, reporting and comparison reruns. Initial kernel construction, caching and machine load can dominate small runs. Repeat in a controlled environment before making resource decisions.

**Capacity.** The review limit is independent of the deep threshold. Take the largest prefix of eligible scores that fits without splitting an exact tie. A large tied group can leave capacity unused. Saved reviews are relative to inspecting every input. The workload denominator includes unsupported systems and unlabelled controls. Reported misses are known positives outside the prefix. The remaining unlabelled systems can hide additional positives. The slider is exploratory. Evaluating a threshold tuned on a labelled release requires independent data.

**Novelty.** Inspect signed profile extrema, peak location, amplitude relative to noise, flatness, roughness, largest adjacent difference, third moment and occupancy. No differences cross a gap. Profiles need 18 measured bins and five outer measurements. At least three distinct proposed hosts on one sector, detector, cadence length and spacecraft cadence index with peak departures of at least five noise units and cosine similarity of at least 0.9 to the anchor form a warning group. Greedy grouping follows stable ID order with at least 15 overlapping bins. The diagnostic cannot separate common electronics from shared sky light. These profiles are set aside for novelty only. Missing clocks leave this test unavailable.

For the remaining population, scale each coordinate by its interquartile range divided by 1.349 with a 0.08 floor. Rank by Euclidean distance to the fifth neighbour, omitting self. Keep five comparable profiles and any similar warning anchor. With fewer than six comparable systems no rank is issued. This explores folded event shapes and can miss variability outside the input window.

## Release format and attribution

Use UTF-8 JSON, finite numbers, at most 8 MiB per input and 1–2,500 independent systems. See the generator for all fields. Use a distinct name and a later ISO calendar date than the comparison release. The `kind` must agree.

| Field | Meaning |
|---|---|
| `name`, `date`, `population`, `kind` | Release identifier, information cutoff, how the sample was drawn and outcome basis. Use simulation, proxy, independent or unlabelled. |
| `method`, `threshold`, `records` | central or flexible, fixed positive score cut and the array of systems. |
| Per record, `id`, `target` | Stable signal ID and catalogue target. Keep these identical across releases. Do not reuse a target for multiple signals or a raw acquisition across systems. |
| `sector`, `detector`, `product`, `tick` | Three text labels and a nonnegative spacecraft cadence index for the event, or null. Identify both camera and CCD. Only supply an index for a common spacecraft clock and an unambiguous event. Never substitute a folded phase, barycentric time or nominal period. |
| `flux` | The [31-bin flux measurement](replay.md) including observation and availability dates, acquisition IDs, losses, noise, duration, period, exposure, magnitude and contamination. Availability must cover upstream processing and ephemeris choice. |
| `catalogue` | Proposed `host`, `radius_solar` and host light `fraction`. Use null for unknown radius or fraction. |
| `review`, `truth`, `probability`, `control` | Existing judgement (unreviewed, hold, accept or dismiss), binary reference (positive, negative or null), optional external positive forecast in [0,1] or null, and explicit boolean control membership. An unlabelled release requires null outcomes. Keep label provenance with the release. |

Use `--against` with `--benchmark` to compare every matched profile. Inputs changing together can have interacting effects. Starting with the earlier result, independently substitute new observations, catalogue, method and cut, review or truth. The method row applies the new analysis policy to the old data. The observation row runs the old policy on the new data. Combined-only changes are flagged. A single substitution is a sensitivity check. Multiple substitutions affecting the same field preclude a unique attribution.

High scores gained and lost differ from added and absent systems. A shifted signal remains high with a changed period, fitted duration, depth or host. Compare reported numbers at full precision. Small shifts may be scientifically immaterial. The conditional radius proxy uses the host radius times the square root of fractional depth divided by host flux fraction, omitting unsupported geometries. A dark, small companion on a uniform disk is assumed. Do not use this proxy as a physical fit.

A changed claim or changed observation or stellar evidence marks a case affected. Recommend reopening only previously reviewed affected systems. Neither prior decisions nor files are overwritten. A forecast change alone affects calibration diagnostics. Selection changes alone leave previously matched claims intact.

**Drift.** Compare the changing population with the intersection of declared controls with unchanged measurements, stellar solution and known label. Compare paired calls before applying a review budget. The two-sided exact McNemar test counts only discordant calls. Check the paired denominator. A missing control sample gives no directional evidence. Inspect unscored fractions, missing clocks and forecasts, score quartiles, error rates and total variation of observing categories. Brier loss and expected calibration error use externally supplied forecasts with known outcomes, with five equal-width reliability bins including 1 in the last bin. Both metrics can move under selective follow-up.

## Resume an observation watch

```sh
uv run --locked missing-light survey watch field/gap.json --state field/watch.sqlite
uv run --locked missing-light survey watch field/backfill.json --state field/watch.sqlite
uv run --locked missing-light survey watch field/backfill.json --state field/watch.sqlite --json
```

Each call ingests a local feed. There is no background polling. The first receipt identifies missing batch 2. The next fills it and distinguishes a revised product from new sector coverage. The last is a replay with zero additions.

Use one dedicated database per `stream` and fixed `targets` list. Assign stable positive sequences starting at 1 to immutable local notices. Set `through` to the highest sequence expected, even when some are unavailable. Each member of `notices` contains `seq`, `sector`, `product`, `expected` target IDs, `available` mapping IDs to processing editions and `dispositions` mapping IDs to known catalogue judgements. A sector and product notice replaces its coverage snapshot. Dispositions are updates only. Do not submit a partial listing as complete coverage.

Alternatively use an item like `{"seq":4,"inventory":"sector16.json"}` in the feed. Supply a sibling JSON file from [survey inventory](survey.md). Only watched TICs are retained. Processing codes identify editions. They cannot expose a silent byte change under the same code. A new sector means first observed in this local history. A different product in the same sector is separate. Neither alone establishes new astrophysical variability.

Up to 1,000 targets, 10,000 batches and 32 MiB of normalized notice data are supported. A conflicting reuse of any sequence rolls back the batch. Coverage gaps are independent of delivery gaps. The cursor advances only through consecutive batches. Later history is provisional while gaps exist. Late notices can supersede prior interpretations. Reconcile using `events`, `additions` and `superseded` in the JSON receipt. Repeated feeds return the full current history, including after an interrupted read. Back up the SQLite file when closed. No remote messages are sent.
