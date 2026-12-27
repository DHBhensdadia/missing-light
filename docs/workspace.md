# Local observation workspace

The development checkout adds a browser interface to selected Python analyses. Use this for a private study on a trusted computer. The [file-only atlas](atlas.md) still works on its own. The published 0.1.0 download predates this interface.

## Start and stop

Set up the [checkout](../README.md#check-your-installation) and a [private working directory](privacy.md). From the checkout, with the parent directory already created, run

```sh
uv run --offline --no-sync missing-light desk "$HOME/missing-light-study/workspace"
```

Keep the terminal open. Select **Open workspace** in the study library. If a browser cannot open automatically, add `--no-browser` and open the printed private address on that same computer. Press Ctrl+C in the terminal to stop. Close the tab as well. Restart with the same workspace directory to see stored observations, runs, notes and requests. Select the observation or request again. The browser never starts a job on reload.

The launcher binds only to 127.0.0.1 on a temporary port. The private link lets its holder use this workspace during this session. Opening it removes the fragment from the address bar and retains access in tab session storage when available. Closing or refreshing the tab can lose unsaved edits. Never post the address, forward the port, run a proxy in front of it or share a browser profile. Use one launcher per study. The launcher does not provide user accounts, remote access or protection against other processes on your machine. Keep observations, backups, downloads and the browser profile private.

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
