# Independent review of folded signals

Two people inspect the same measurements separately. A coordinator can compare their reasons as soon as both have answered a case, request a third judgement and export a frozen copy for another analysis. Everything runs locally.

Use a private directory. The coordinator controls the original release, plan, database, reports and returns. Keep these files off shared drives. Give each reviewer only their own HTML file. The database contains the assignment map and individual answers in clear text. Anyone who can read it can bypass the blind. Aliases, checksums and file permissions cannot authenticate people or prevent recognition of a familiar light curve. Arrange separate, trusted transfers and use distinct people.

## Try a controlled release

From a checkout with the package installed, use a fresh directory for each campaign.

```sh
python examples/release_trial.py trial
python examples/review_trial.py trial/current.json trial/plan.json
cd trial
missing-light review plan work.db current.json plan.json
missing-light review packet work.db North --html north.html --save north.json
missing-light review packet work.db South --html south.html
missing-light review report work.db --html allocation.html
```

The example assigns artificial deadlines, costs, permissions and science priorities. It demonstrates the workflow only. Replace them before using [your survey release](survey-review.md). Validate the right to share each input. Keep the seed, input set, reviewers and selection policy fixed before inspecting returns. Record who was actually contacted. The report counts allocated cases as invitations even if someone never received the file.

The plan uses the following fields.

| Field | Meaning |
|---|---|
| `reviewers`, `adjudicator` | Two reviewer aliases in comparison order and a third distinct alias |
| `as_of`, `seed` | Plan date on or after release in YYYY-MM-DD and an integer from 0 through 4,294,967,295 |
| `limit`, `random`, `minutes` | At most 500 pairs, at least one random pair within this cap, and total minutes for the two initial reviews |
| `products`, `minimum_value`, `min_ambiguity`, `due_by` | Target filters. Empty product list admits all products. A date requires a known deadline on or before it. Use null for no date filter. |
| `items` | Each system ID maps to minutes **per reviewer** (1–1440), a deadline or null, science value (0–5) and evidence access (`private`, `team` or `public`). |

### How the queue uses time

The release has one signal per system. Reserved controls and private inputs stay out. Require at least three measurements in each flank beyond ±0.7 durations and three in the central ±0.3. Exposures longer than the event are ineligible. Draw uniformly without replacement from the remaining systems in ID order, before applying target filters. The time budget must accommodate even the most expensive possible random draw. Never redraw because the result is inconvenient.

The survey fit uses a finite exposure, a transit chord and a fitted linear baseline. For score *s* and positive release threshold *t*, ambiguity starts at exp(−|s − t| / t). An optional forecast *p* raises it to at least 1 − |2p − 1|. A conflict is a disagreement between *s* ≥ *t* and *p* ≥ 0.5. A missing forecast supplies no conflict. Scarcity is one minus the square root of the eligible share in a brightness and contamination group. The group boundaries are magnitude 12 and contamination 0.2. Urgency is 1 / (1 + days remaining / 7), with overdue dates treated as today and absent dates given zero weight.

Rank remaining targets by (twice the conflict indicator + ambiguity + scarcity + urgency + value / 5) divided by paired minutes. Break ties by ID and skip cases that no longer fit. This is a transparent scheduling heuristic. No optimality or expected discovery rate is assumed. Earlier reviews and reference labels stay out of the ranking. Forecasts supplied by the coordinator still need an independent training history. Keep the random arm separate from any fitting or tuning. The coordinator can inspect each exclusion under **Outside allocation**.

## Inspect and return answers

Open the HTML locally. Random ticket order differs by reviewer. Each form contains only its own tokens, alias, binned losses, noise, period, duration and cadence. The horizontal axis is time from the supplied centre in durations. Positive brightness loss points down. The strokes show the supplied bin noise. Gaps are unobserved.

1. Tap the profile or use the slider and arrow keys to select a measured bin. Choose candidate for follow-up, reject or uncertain. A candidate is a request to investigate.
2. Record confidence and a single-line reason tied to that measurement. Private notes are visible to the coordinator. Team and public permissions allow later export including the alias and recording time, within the evidence restrictions.
3. Check **Include this answer**. Editing it clears the check. Use **Save private draft** before leaving the tab. Resume with the same assignment and keep the draft on your own machine.
4. Use **Check return** and inspect the list before download. Send only the return file. Partial answers are welcome. A later return may include the same answers or new tickets. A changed answer cancels the entire import.

The coordinator imports the downloaded files under their local names and builds fresh snapshots. Output paths must be new.

```sh
missing-light review receive work.db return-north.json
missing-light review receive work.db return-south.json
missing-light review report work.db --html paired.html --json > paired.json
```

One answer stays hidden in the report. Once both arrive, inspect each note at its marked bin, alongside the fit, catalogue and any reference label. The report is private even if every note is shareable. To adjudicate, choose a completed system from the report and supply a third answer in a file such as `decision.json`. Replace all example IDs and bins here and below with measured ones.

```json
{"verdict":"uncertain","confidence":"low","bin":15,"reason":"The centre is shallow relative to both shoulders.","access":"team"}
```

```sh
missing-light review adjudicate work.db T0545 decision.json --author Meridian
```

**Sample & response** compares invitation and paired-return shares with the eligible population. Compare the two arms separately. Joint candidate yield bounds assign all missing pairs first to other outcomes, then to joint candidates. These are bounds within invitations. They exclude sampling error. Disputes per hour use the full assigned time. The original three-category table includes uncertain votes. Cohen’s κ uses the observed marginal rates for expected agreement and is undefined without pairs or when expected agreement is one. Agreement can be high even when both people are wrong. Neither selective returns nor a targeted queue establishes population prevalence.

## Check what will leave the workspace

After both answers arrive, inspect the proposed exchange in a private terminal. In the atlas, search for **privacy** and open **Before sharing** under collaborative reanalysis.

```sh
missing-light review export work.db T0545 --audience team --preview
missing-light review export work.db T0545 --audience team --preview --json
```

The first command shows the audience, fields, permitted names and checksum. The second prints the complete proposed document, including free text. Keep scrollback, redirected output and logs private. A preview leaves the ledger unchanged. Only a saved export can authorize a new reanalysis. If the contents are unsuitable, stop or choose a narrower disclosure. Do not edit a sealed response or pass a report off as an exchange.

To bind a save to what you inspected, copy the full checksum printed after `--expect` into the command below in place of `CHECKSUM`. A changed audience or changed export contents will stop the save. Preview again before continuing.

```sh
missing-light review export work.db T0545 --audience team --save case.json --expect CHECKSUM
```

The snapshot omits internal ledger positions. It retains a case identifier, timestamps, aliases, evidence and the parent checksum of any included refit. Related releases can be linked. The checksum identifies the snapshot content and cannot authenticate the reviewer. Check the [handling guide](privacy.md) before transferring the file.

## Attach an independent fit

If you saved the checked copy above, skip the first line. The shorter export applies the same audience rules to the current contents without comparing a previous preview.

```sh
missing-light review export work.db T0545 --audience team --save case.json
missing-light review refit case.json --author Delta --method flexible --mask 8 --bin 15 --reason "Check sensitivity to the ingress shoulder." --access team --save alternative.json
missing-light review attach work.db alternative.json
missing-light review report work.db --html compared.html
```

Only the middle analysis command needs to travel with the case to another machine running the same software. The export includes the measured profile and permitted annotations. Team exports may include team and public contributions. Public exports require public input and omit all other notes. Neither command publishes anything. Review free text for personal or sensitive material before any transfer.

Use `central` or `flexible` for the template search. Repeat `--mask` to exclude additional bins. The note must refer to a retained measurement. Compare depth and conditional error with the original. Correlated noise, blending and template selection can all affect the result. The receiving coordinator verifies the issued parent, recomputes the fit and stores that local result. Floating-point comparisons allow relative error 1e−10 or absolute error 1e−9. Earlier issued snapshots remain valid branches with their own parent and sequence. A contributor gets one analysis per case and cannot widen the input permission.

If the process stops after writing a file, run `missing-light review verify work.db case.json` before transferring it. A file can be complete even if the issuance transaction rolled back. An unrecorded file must stay private. The check is read-only and accepts earlier issued snapshots. It does not check whether permission has since been withdrawn outside the ledger.

Keep a [verified recovery copy](snapshots.md) of the SQLite file and the original files for recovery. Reopening the same campaign preserves ticket mapping and order. A new plan creates a different assignment even with the same seed. Retain the original if a correction is needed. Start a separate campaign for changed evidence or assignments and document why. This workflow has no server, notifications or automatic training step.
