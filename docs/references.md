# Would a different label change the result?

A reference collection keeps one clock per signal and a history of claims about it. The **target** is the object being studied. A **host** is the source a particular claim attributes the signal to. One target can have several periodic signals and a nearby host can contaminate several targets.

The evaluator asks a narrow question. Among uniquely matched periodic alerts with usable reference labels, how often does the proposed planet decision agree with each label policy? It also reports the alerts and reference windows left out of that calculation.

## Try the controlled example

Run from a synced checkout with the environment active. The [example generator](../examples/reference_trial.py) writes four simulated light curves, a private reference file and two predetermined alerts to a **new** directory. The directory below is ignored by Git. In an inactive environment prefix commands with `uv run --offline --no-sync`.

```sh
python examples/reference_trial.py runs/label-study
cd runs/label-study
missing-light reference inspect study.json star-3
missing-light reference split study.json --json > split.json
missing-light reference split study.json --audit split.json
missing-light reference verify study.json .
missing-light reference project study.json series-3 series-3.json > input.json
missing-light reference compare study.json alerts.json --tables .
missing-light reference compare study.json alerts.json --tables . --json > evaluation.json
```

The example simulates all four roles. The alerts deliberately use the injected periods. This checks the evaluator and provides no evidence of detection performance.

| Rule | Alert A | Alert B | Correct / scored |
|---|---|---|---|
| Agreement | Planet | Excluded after conflicting claims | 1 / 1 |
| Latest | Planet | Rejected after reassessment | 1 / 2 |

Both runs use the very same predictions. Only the denominator and the interpretation of alert B change. In `evaluation.json`, inspect `changed`, the two confusion matrices under `policies`, `alerts[].candidates` for timing residuals and `unrecovered` for missed or unsupported signal windows.

## Construct a reference collection

Keep the study, split, predictions and all reports private. Store a new snapshot after an update. Reusing predictions with a different snapshot fails, even after a formatting change. Archive the original bytes, observation preparation, software revision and reasons for any changes.

One starting point is a UTF-8 CSV extract from the [NASA Exoplanet Archive TOI table](https://exoplanetarchive.ipac.caltech.edu/docs/API_TOI_columns.html). Use these exact [TAP](https://exoplanetarchive.ipac.caltech.edu/docs/TAP/usingTAP.html) columns in order.

```text
toi,tid,tfopwg_disp,pl_orbper,pl_tranmid,pl_trandurh,rowupdate
```

```sh
missing-light reference import-toi extract.csv --captured 2025-03-01 --first-blind-sector 30 > reference.json
missing-light reference inspect reference.json TIC:12345 --json
```

Use your actual acquisition date and preselected sector boundary. The adapter expects complete periodic rows, including update time. Incomplete ephemerides, duplicate identifiers and unrecognized codes fail the import. Keep omitted rows in a separate exclusion log. A blank disposition becomes UNKNOWN. The importer preserves the CSV hash and update time, uses acquisition for conservative availability and assumes no host for a generic FP. The archive field specifies BJD. The importer leaves its scale unresolved. Supply independently verified BJD_TDB ephemerides with source records before comparing or projecting. Changing a string cannot convert a clock.

For manual curation use the generated `study.json` as a complete example. Schema 1 requires the following fields, without extra keys.

| Object | Contents |
|---|---|
| Snapshot | `schema` 1, `captured` acquisition date, `as_of` inclusive evidence cutoff no later than acquisition, `clock` BJD_TDB or BJD_unspecified, `first_blind_sector` positive integer, `signals` and `observations` lists |
| Signal | Unique `id`, canonical `target`, `period_days`, `epoch_bjd`, `duration_hours`, ephemeris `source`, `available` date, `claims` list |
| Claim | `source` with release and locator, `available` date, `disposition`, `host` star identifier or null. Keep contradictory claims separately. |
| Observation | Unique `id`, `target`, positive integer `sector`, inclusive span `start_bjd`, `end_bjd`, lowercase `sha256` of the exact [prepared table](investigations.md), Boolean `known`, potentially contaminating star IDs in `neighbors`, observation IDs in `parents` for derivatives |
| Prediction file | `snapshot` SHA-256 of the reference file, one `role`, `alerts` list. Each alert has a unique `id`, `observation` ID, `epoch_bjd`, `period_days` and a Boolean `planet` decision for the target. An empty list is valid. |

Dates use YYYY-MM-DD. Use decimal strings for epochs, bounds, durations and periods, with up to nine integer and eighteen fractional digits. Use consistent canonical identifiers. Common TIC spellings normalize to TIC:number. Resolve other catalogue aliases before preparing a study. Each input file is limited to 8 MiB. Comparisons are capped at 250,000 reference and alert pair checks, charging at least one check per applicable reference window.

## Keep test evidence separate

1. Declare the sector boundary and group identities before viewing results. Mark previously inspected examples `known`. Include every parent and contamination link. A connected group includes shared targets, every proposed host, neighbours, identical table hashes and transitive derivatives. Even a disputed or later host link can require isolation. It supplies no scoring label.
2. Quarantine any known group or group crossing the sector boundary. Groups entirely in later sectors become blind candidates. Earlier groups are sorted by the SHA-256 of their sorted observation ID list and assigned in a repeating train, tune, calibrate, train, train order. This gives separate roles even for three earlier groups. Inspect group sizes and empty roles. There is no class balance guarantee. Freeze the split before learning since adding a group can change assignments.
3. Save the split JSON. Audit it after transfer. `verify` expects one `ID.json` per record, including quarantined records. It checks file hashes, targets, time spans, declared upstream files shared across roles and duplicated series. The duplicate screen compares the full multiset of finite absolute times and binary64 flux pairs ignoring header, row order, flags and time origin. Repeated series are rejected even within one role. Changed subsets and near-duplicates need explicit lineage.
4. Project individual tables for the worker. Supply **only** the projected time, flux and quality arrays with their reference date and scale. Use neutral job names and keep the ID mapping with the evaluator. Keep catalogue periods, status, filenames, other metadata, study and split away from the worker. Check the provenance of numerical inputs and fit transforms only on training data. Undisclosed preprocessing, encoded labels, missing edges and prior exposure cannot be detected reliably by a file checker.
5. Collect and freeze predictions before comparing with references. The evaluator attaches input hashes for reproducibility. Use `--tables` for the full check. Without it, the result explicitly records a manifest-only comparison. File hashes do not enforce chronology, authorization or secrecy. A study becomes previously examined after inspection. Keep its results out of later blind claims. The sector holdout evaluates different systems in later sectors. It does not simulate all historical data releases.

## Match and interpret

Match only against a reference on the observation target, using the declared BJD_TDB span. At least two reference centers are required. Align the nearest predicted cycle to the first center. Compare that residual and the last residual after accumulating the signed period drift over the same cycle count. For a linear ephemeris, every intermediate residual lies between them. Require both absolute values to be at most one quarter of the reference duration, using rational days. Never wrap the last error independently. Half-period and both parities of double-period alternatives are separate alias diagnostics requiring at least two aligned centers.

Only a unique exact-period match in both directions receives credit. Duplicate alerts or competing exact matches remain ambiguous. Aliases alone cannot earn credit. The span counts predicted centers, including gaps. Coverage, timing variation, uncertainty propagation, single events and end-to-end completeness require separate analyses.

The **agreement** rule requires the same binary interpretation throughout eligible history. **Latest** considers all claims tied on the newest available date, allowing a later reassessment to supersede earlier classifications. Claims or clocks beyond the cutoff supply no answer. Both rules abstain on any unresolved disagreement over host identity. CP and KP require an explicit matching host. FP, FA and EB reject a planet interpretation for that alert. They remain distinct in the source history. A generic FP cannot identify an eclipsing binary. PC, APC, UNKNOWN and absent claims supply no definitive answer. Unmatched alerts and unlabelled stars never become automatic negatives.

Counts are per alert and observation. Multiple observations of one system are correlated. Unscored rows carry reasons, an empty denominator yields null accuracy and the terminal shows n/a. Success exits 0 even if no label was usable. Invalid data, unsafe assignments and stale reports exit 2.
