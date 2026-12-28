# Local observation workspace

Missing Light 0.2.0 includes a browser interface to selected Python analyses. Use this for a private study on a trusted computer. The [file-only atlas](atlas.md) still works on its own. The 0.1.0 download predates this interface.

## Start and stop

For a [verified installation](release.md#install-the-verified-build), use the same `root` as during installation. Choose a private directory outside the installation with an existing parent. From the trusted source directory run

```sh
python3 -I scripts/deploy.py "$root" run -- desk "$HOME/missing-light-study/workspace"
```

For development, set up the [checkout](../README.md#check-your-installation) and a [private working directory](privacy.md). From the checkout, with the parent directory already created, run

```sh
uv run --offline --no-sync missing-light desk "$HOME/missing-light-study/workspace"
```

Keep the terminal open. Select **Open workspace** in the study library. If a browser cannot open automatically, add `--no-browser` and open the printed private address on that same computer. Press Ctrl+C in the terminal to stop. Close the tab as well. Restart with the same workspace directory to see stored observations, runs, notes and requests. Select the observation or request again. The browser never starts a job on reload.

The launcher binds only to 127.0.0.1 on a temporary port. The private link lets its holder use this workspace during this session. Opening it removes the fragment from the address bar and retains access in tab session storage when available. Save drafts before closing or refreshing. A coordinator note keeps its own unsaved text when you change cases. **Discard edit** restores the saved text for that case. A browser may warn about pending edits, but a forced quit can still lose them. Never post the address, forward the port, run a proxy in front of it or share a browser profile. Use one launcher per study. The launcher does not provide user accounts, remote access or protection against other processes on your machine. Keep observations, backups, downloads and the browser profile private.

## Follow a single measurement

1. On **Import and clock** choose **Try a simulated night** and **Preview audit**. There are 95 slots, 90 recorded rows and 88 usable values. Locate the five-slot gap. Expand the native rows and look for the flag and missing value. **Cancel preview** leaves the observation register unchanged.
2. Select **Save revision**. Repeat the same import to check deduplication. A changed mapping or different bytes require a new preview. The revision stores the original bytes, clock audit and prepared table when usable. Download the original separately to compare with your file.
3. Choose **Compare reductions**. Try the default fit, then protect a 1.2 h event at BTJD 1.45 with a 1 d period. The two segments share one horizontal scale. Look at support near the gap before interpreting an apparent loss. A conditional loss needs actual event support. **Inspect full comparison** opens the detailed reader.
4. On **Noise and rotation**, try a lag of 1000 slots. The absence of usable pairs leaves the statistic unavailable. Lag pairs need measured cadence identifiers, clean samples and elapsed times within the greater of 1 ms and 1% of one cadence. This descriptive statistic cannot establish a periodic signal.
5. In **Evidence history**, save a draft. Change observation and try to attach the note. Review the original parent before attaching. Only explicitly saved drafts survive closing the session.
6. On **Reproduce a run**, open the historical record or replay it. Replay checks the stored input, settings, Python implementation files and recorded dependencies. A changed environment withholds recalculation. A matching environment allows comparison of numerical output excluding profiling times. An exact replay does not establish a physical interpretation.

## Compare possible periods

1. Under **Signals** open **Period search → Simulated observations → Save two dips and a gap**. This saves a synthetic CSV through the same import audit as a local observation. The injected period is 3.2 days. Each exposure lasts 300 seconds on a 360-second cadence. **Search periods** tests discrete periods. Click a point or step through the grid with the keyboard to inspect the widths actually tested. A score measures fit under the stated assumptions. Treat it as exploratory.
2. **Compare cycles** opens two clocks on the same data. In the simulation, the leading period near 3.20 days and its double near 6.40 days have equal scores. The middle crossing of the shorter clock falls in a gap. Choose that cycle to see why it cannot reject the shorter period. Try the half-period as a rival and look at covered windows with little loss. Use **Time scale** to enlarge the crossing. The zoom uses each clock’s trial duration. Select a bin and step through its contributors, then **Swap clocks**. The row and native timestamp stay with the exposure. Use **Enlarge plot** on narrow displays.
3. **Depth and contacts** takes the selected search clock or an independent epoch in JD TDB, period in days and duration in hours. Inspect the integration marks, fitted averages, contact errors and residuals. Compare two three-band measurements on one visit to see exactly which samples enter or leave. This draft leaves the fitted result unchanged. Try **Save truncated dip** to see what happens without a complete baseline.
4. On **Physical interpretation** compare competing paths, select a cycle and move along the chord. The disk depicts the selected model at mid-exposure. The flux fit integrates over each exposure. The relative radius depends on geometry, limb darkening and dilution. To try a dimensional conversion with the simulation, supply the fictitious [stellar profile](../examples/stellar.json), TIC 17 and solution `photometry`. Withdraw the scale and fit again to see the absolute size withheld. For an atmosphere comparison supply a passband, reference and both quadratic parameters in the q convention with their uncertainties. Use the full report for competing solutions and conditional errors.

**Visits and search settings** accepts up to sixteen distinct, prepared visits of one target in the same flux column and units. Separate different integration widths into different visits. Check that intervals do not overlap. The periodic loader accepts at most 40,000 input samples and individual methods impose further limits. Measured errors are normalized to ppm by each visit’s median. A positive override replaces all weights with equal uncertainty. The desk uses original quality-selected observations. A reduction preview does not silently replace them. Masking creates a child search and retains its parent. A physical or contact fit uses the input mask of its linked search. Use an explicit masked rerun to remove a competing signal before fitting another.

**Sparse events** works independently of a periodic fit. Test two windows for integer recurrences, inspect competing shapes and check what was actually covered. Use only a trusted local model for an experimental sequence comparison. **Compare transit shapes** on the search page can freeze a prediction with sufficient support. Keep the test visit out of training. Import it separately, restore the saved comparison in **Reproduce a run** and select the later revision on **Period search**. The original prediction must replay before scoring the withheld visit. Choose **Inspect full report** for the specialist views.

Search scores, local uncertainties and learned proposals do not establish a detection or a calibrated probability. In simulated correlated-noise controls the two searches each crossed threshold in at least 19 of 24 cases. Under shifted sampling the two isolated-event methods each recovered only 3 of 48 events. These are stress tests of particular settings. Check actual support before interpreting any estimate.

**Save run JSON** exports the verified record, including any supplied model or profile. Keep it private. It is an inspection copy. Back up the full private workspace to preserve source bytes, dependencies and replay. A changed engine can prevent exact replay. An unchanged engine can still produce a different numerical result. When that happens the replay shows the first differing field and both values. Use **Inspect replay** to compare the new calculation against the saved signal report before leaving the page. The original record stays readable.

## Trace the source of a dip

In **Diagnose**, use **Aperture and pixels → Open simulation**. At cadence 801, move two cells right from the centre to column 6, row 4. Add the cell and choose **Measure draft**. It adds about 153 electrons per second in this frame. Across the common usable exposures the fitted depth rises from about 1.04% to 1.93%. Reset the mask or reopen the draft from Saved evidence. The original stays available.

* **Missing-light location** keeps the same cell selected. Compare expected light A with the in-event estimate B at the same pointings. Positive A − B is missing flux. The common stretch keeps a weak loss faint. Select Companion and inspect the light-centre displacement. Contours use the measurement covariance alone. The competing source predictions also have model uncertainty. A nearby star can explain a dip without being its only possible cause. Try the missing catalogue, moving-source and detector-only simulations.
* **Competing explanations** uses a separate time series. From Period search load the two-dip simulation, run the search and follow the selected clock into this view. Inspect individual samples of alternating events, the secondary search and a rival explanation. Only measured cycles can support a comparison. Missing parity and missing orbital phases leave questions open. Attach a concern to a specific hypothesis and revisit the run in Evidence history. Notes stay in the local study.
* **Shared clocks and artefacts → Compare two detectors** separates simultaneous acquisition warnings from matching orbital predictions. Compare both cameras or CCDs, then inspect the measured cycle pairs. Neighbours share a vote. Period agreement alone leaves the source unresolved.
* **Host predictions → Freeze simulated study** records the training inputs, proposed visits, priors and predictions. Compare the depth and both shifts before opening a later observation. Freeze a different prior and try the same sector. Each test retains its own forecast and earlier results.

### Supply independent studies

Use the [pixel study](pixels.md), [localization](localize.md) or [shared signals](signals.md) JSON format. Choose one manifest. Select every file it references as an attachment, including the nested pixel study for localization. Use unique plain filenames and a combined size up to 34 MiB. Use the terminal for larger files. Without a supported sky projection, only detector evidence is available. The [diagnostic comparison](vetting.md) accepts a saved search or a manually specified epoch in JD TDB, period in days and duration in hours.

**Prepare a host test** saves measurements from the original Pipeline aperture on supported stationary fields. Inspect the joint covariance, model response and missing-motion flags. Supply this training information, plausible alternatives and proposed designs in a [host study](challenge.md). Location and host studies are opened separately so the software never silently chooses a target or priors. After freezing, supply the corresponding later measurement JSON. A Pipeline design can also take a pixel study and its attached FITS files. The later precision must satisfy the frozen budget.

Treat all weights as conditional on the supplied scenarios. The workspace records sector access for opened pixel fields, training and later attempts. It separates simulations and observations, conservatively grouping targets by sector within each. An attempted opening counts against the selected design even if validation fails. The record cannot establish independence across workspaces, external tools or incorrectly labelled inputs. Keep an independent record of any previously inspected data. Use **Save private record** only in a private location. It can include original files. Retain the complete workspace for linked evidence, concerns and access history.

## Measure sensitivity and survey support

Open **Validate**. Each page has a simulation and a saved evidence picker. A report belongs to the run named above it. Changing inputs cannot revise an earlier run. Keep private downloads with the original observations. Prepared studies use the linked command formats, with plain filenames for attachments. Use the terminal for large studies. Select at most 99 attachments and keep the set under 34 MiB.

1. **Uncertainty and alarms**. Choose **Check this search against noise** on a saved period search to bring its masked observations and selected clock here. Check the search range, branches, seed, block lengths and number of replicas before replay. Compare the count crossing the threshold with the count reaching the observed maximum. With 39 replicas and no exceedances, the smallest corrected rank is 1/40. A new grid or a new reduction needs new controls. **Audit fit** examines the supplied clock and assumptions separately. See [search reliability and priors](reliability.md).
2. **Reference sets and splits**. Try an unsafe split. Follow the connected reductions, then use the grouped split. With your own [dated snapshot](references.md), supply a proposed assignment to test it. Attach the complete set of observation tables named by ID to check numeric duplication. The snapshot alone cannot establish that two files contain different measurements. Only permitted, dated labels are displayed. Keep snapshots and original source data with the coordinator.
3. **Controlled trials**. Freeze a simulated pair or load the anonymous manifest and all its curve files. For [blind comparisons](trials.md), submit a decision or explicit abstention for every curve from each method. Empty method inputs run the two built-in searches. Open a matching key only after both returns are fixed. Check the original control before interpreting any injected recovery. A pre-existing match in either method removes the pair from both denominators. The open injection exercise is for development.
4. **Sensitivity and misses**. Choose **Map simulated field**. Select the cell at 0.3 days and radius ratio 0.015. Zero of twelve survived review. Compare with 0.9 days and 0.28, where no injections were made. Use the arrow keys and phase selector to follow an individual loss. Change the count to compare detected, reviewed and eligible samples. [Pixel recovery](recovery.md) and [prediction scoring](reliability.md) answer different questions. Freeze a prediction file before scoring it. Compare interval coverage among measured signals with coverage among all signals.
5. **Population inference**. Compare [survey estimates](population.md) with the observed counts, host allocations, eligible stars, recovery and geometric support. Use **Remove calibration** to inspect a missing cell and one with zero recoveries. Both prevent a combined rate. Compare proposed extensions with the same simulated seasons.

Use separate private workspaces for analysts and coordinators. Opening answers makes outcomes visible in that workspace. Repeat warnings count prior scores recorded there. They cannot prove independent custody or detect work done elsewhere. Anonymous curves, submissions, survey records and private downloads can still identify a study. These examples demonstrate procedures. Their thresholds, fitted uncertainties and rates require independent validation for a real survey.

## Plan and reconcile observations

Open **Plan** or find a method by name. Each example starts a separate simulated study. Moving between tools does not assume the same star, clock, instrument or fit. For your own study, verify these independently before comparing results.

1. In **Observing window**, choose **Compare two sites**. On West ridge the transit ends near 05:10. Thirty minutes of baseline takes the visit to 05:40, about 15 minutes beyond the 05:25 cutoff. Switch to Island for the same event. Compare the stale prediction, then **Cross the clock change** and check the UTC offsets of the repeated hour. Read exact boundaries alongside the altitude plot. A window never books a telescope.
2. In **Campaign and returns**, choose **Freeze simulated forecast**. Use **Save forecast and receipt** and keep the SHA-256 independently. Record **Early crossing · Partial baseline**. The visit is spent but its missing baseline supplies no evidence against the short orbit. Inspect the original forecast. Freeze separate simulations to compare weather loss, a noisy visit and a well measured quiet visit. Replay decision policies against the original forecast, or start **Search earlier exposures** to distinguish a gap from a measured absence.
3. In **Joint evidence**, choose **Fit two instruments**. Inspect the original readings and the per-instrument corrections. Omit an instrument and check which solutions still constrain the system. In imaging, check how many trials fall outside the measured separations before interpreting a contrast limit.
4. In **Timing and dynamics**, compare **Combine observers** with **Shift one clock**. In **Test later epochs**, use the arrow keys to follow one event through timing, duration and depth when available. Change models and check the later open marks separately from the fitted epochs. A withheld revision or a missing event cannot supply a new prediction.
5. In **Orbital light and shape**, try **Measure orbital light**. Compare the surviving terms after allowing for rotation, the sampled phases and the eclipse alternatives. **Compare silhouettes** tests competing profiles. A preferred model is conditional on those choices.

### Use a prepared study

Choose the destination and provide its JSON plan. The linked guides include input formats and reproducible examples.

| Destination | Plan |
|---|---|
| Observing window | [night/1](night.md) and, for a measured contact clock, the verified case ZIP with its independent manifest SHA-256 |
| Campaign and returns | [follow/1 or archive/1](follow.md) |
| Joint evidence | [joint/1](joint.md) |
| Timing and dynamics | [timing/1](follow.md) or [variations/1 or binary/1](dynamics.md) |
| Orbital light and shape | [orbit/1 or profiles/1](light.md) |

Select exactly the referenced tables by plain filename, with no directory components. Keep attachments within 120 files and 34 MiB total. The encoded request including the plan must fit in 48 MiB. Use the terminal for larger studies.

For a real return, prepare the [observation JSON](follow.md) with the selected `test`, the independently saved current `forecast` digest and any required photometry. Enter that same digest and select **Verify and record**. Save the new receipt before the next visit. Each accepted return adds a record and preserves the original. If the receipt has changed, check the latest history before preparing another submission.

Back up the whole private workspace, including the `review-*` directories. Reopen the saved study to recover its reports and accepted returns. Comparison controls run temporary alternatives. They do not replace a saved fit. Keep downloads private and close finished reports to free reader slots.

## Review a campaign

Use **Review** in the local workspace. Keep its entire directory private. Each new study has a separate `review-…` folder with its own inputs and receipts. The coordinator has access to the assignment map, submissions and instructor material. Give reviewers only their assigned packet. Anyone with access to the coordinator's machine could read those files.

### Compare predictions with evidence

In **Learning and calibration**, start a simulated pilot and reopen it from Saved studies. Finish the fit locally or move the request to a trusted worker. The pilot fits two trees. The complete example fits 216. Compare the model's adjusted scores with the observed frequency and count of labelled signals in each bin. A missing mark means no support. Inspect a single prediction across the raw, calibrated and adjusted stages. Keep cause, location and reliability separate.

- **Portable training**. Save the request ZIP and extract its three files into a clean `request` directory. Follow the [worker instructions](training.md) on an identical checkout with locked dependencies. The request contains labelled development data and blind test measurements. Keep the original test file at home. Select every JSON file in the worker's return directory on the original pilot. The workstation reproduces each forecast before scoring against the held-out labels. An additional [sample](classification.md) is scored separately and temporarily. Keep its original file.
- **Compare orbit views**. The [orbit experiment](orbital.md) uses separate development and test manifests and all referenced tables. Compare local, orbital, transfer and pretraining results at fixed capacity. Rankings do not authorize a disposition.
- **Historical replay**. Freeze the [dated snapshot](replay.md) and catalogue before opening later outcomes. The key must match the original bytes. Read the later date and basis for each answer. Earlier TESS reconstructions agreed with modern proxies on 6/13 and 7/14 answered cases. These small retrospective samples cannot establish the reliability of a future decision.

### Hold a review budget

1. In **Survey triage**, preview the simulated queue with 300 paired minutes, 24 slots and eight reserved random cases. Try 128 minutes with the same seed. Both plans preserve the same random draw. The other invitations compete for the remaining time. The [screening comparison](survey-review.md) is a separate benchmark. Its capacity slider cannot move a case.
2. Freeze one allocation. Save a private note before closing. A later release can flag pending records for another allocation. Keep the original release files. This check records identifiers and the digest of the later release.
3. Open **Independent review**. Packet 1 and packet 2 follow reviewer order in the [plan](review.md). Use distinct aliases, check permissions, and transfer each HTML file separately. Reviewers can save and restore draft files offline. Only selected final answers go back. Recognition of a familiar signal is still possible.
4. Import returns separately. Missing answers stay sealed. After a pair arrives, compare the original bins, reasons and judgements. For the simulation use the designated adjudicator alias `Meridian`. A resolution preserves the first two answers.
5. Check the audience and preview before issuing a case. Free text can identify people or observations. The reviewer may use a separate private workspace to reanalyse an issued file. Attach a returned refit to the matching profile. Its fit is recalculated locally. An issuance check shows what was released locally. Receipt by another person requires separate confirmation.

## Communicate a measurement

- **Report and handoff**. Build a [measurement case](folio.md) from prepared visits with plain filenames and explicit masks, or start with the simulation. Choose a short printable report, typed event or exposure VOTable, or the reusable ZIP. The latter includes inputs and identifying information. To check a received case, select the unopened ZIP and paste the expected manifest digest obtained separately. The reader checks names, inputs, masks and derived files and repeats the measurement in a fresh directory. Use the command line for multi-revision authoring or larger cases.
- **Teaching and practice**. Compare exposure averages from two ideal profiles. Then record a decision, evidence and note for each window before examining the timing evidence. The second submission reveals feedback. Reopening restores sealed rounds. A new attempt is practice. The teaching examples stay isolated from evaluation.
- **Release and observation watch**. Compare a [pair of releases](survey-review.md) using identical controls alongside the full population. Inspect changes by signal. Try a gap, apply backfill twice and check the contiguous cursor. Importing local feeds never starts background monitoring. Supply the inventory files for any notices that reference them.

For these seven tasks keep each browser submission below 34 MiB, with at most 120 named attachments. Individual science formats can impose smaller limits. Use a trusted local filesystem, keep the workspace closed during backup and protect downloads separately.

## Work with your files

- **Target identity** takes a dated catalogue like [stars.json](../examples/stars.json). Check aliases, observation year and unknown motions. The field is a small-angle illustration. Use the tabulated angular separations for decisions. Inspect a [stellar profile](../examples/stellar.json) separately.
- **Archive and sample** checks a TESS target selection against a saved filename list and optional local products. A list is read as data. Check processing, absent targets, available releases and the eligible parent before comparing samples. Reveal pipeline XML only after a blind review.
- For a mapped CSV, try [night.csv](../examples/night.csv) and [its mapping](../examples/night.json). Choose the file, read its fields, load the JSON or confirm each mapping. Review units, cadence, timestamp position and time scale. An unknown clock can be preserved for audit. It cannot enter timed analyses. Personal FITS needs its mapping including the extension. Native TESS light curves offer SAP or PDCSAP. Compare paired fluxes from the original product under **Reduction comparison**.
- The active revision supplies the reduction, noise and note pages. Catalogue and product checks read only the files chosen there. Save those records explicitly. Advanced survey acquisition, specialist diagnostics and batch controls remain available through **Methods and command reference**.

## Resume or move seasonal work

**Run preparation** groups prepared tables by target. Provide at least two compatible seasons per target. The pilot times one trial per target on the current machine. Time estimates exclude queueing, contention, growth of working files and export. Check available disk and memory separately. Start with **Prepare two simulated targets**.

**Jobs and recovery** verifies input and receipt evidence. Choose **Run one target**, then verify the count. Pause takes effect between targets. After interruption reopen the request and verify it before continuing. Leave damaged inputs and conflicting results separate. Restore the matching originals or prepare a new request. Only completed targets can be reused.

For another trusted computer, including Linux with a local browser, install the same checkout and locked dependencies there. Use **Portable exchange** to export the request. Transfer the downloaded JSON privately. On the second computer, launch a different private workspace, import the request, run the pilot there and complete the targets. Export a verified return. On the first computer, select the original request and verify and attach that file. An identical result adds zero records. Measurements are present in outbound packets. File checks establish consistency, not the sender's identity.

Use the [directory job commands](jobs.md) for headless workers, large requests or explicit budgets. Browser transfers use a versioned JSON envelope with at most 24 MiB of decoded members, up to 2048 members. Individual readers have their own limits. Mapped CSV field preview and prepared JSON tables are limited to 8 MiB each. The launcher accepts at most 48 MiB per encoded request. Use trusted files and small pilots. Compressed files and dense searches can require substantially more memory than their input size.

## Recovery and maintenance

Stop the launcher before copying the entire study directory. Preserve the originals independently. Keep `observations.sqlite`, `worker.sqlite` when present and the request directories together. Test the copy in a different private folder. Do not rename individual request files or substitute an older program for the matching source checkout. To return to the previous workflow, stop the launcher and reopen a standalone atlas with your original inputs.

For a disposable browser check, install Playwright Core and a local Chromium browser separately. Set `CHROME_PATH` to its executable and run `node tests/desk-browser.cjs .venv/bin/missing-light` from the checkout. The test uses simulated inputs, starts and stops its own local session and removes its temporary study.
