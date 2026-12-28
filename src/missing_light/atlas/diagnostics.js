// Attach independent studies to the same desk without silently changing its light curve.
function diagnosticDesk(ui) {
  const {
    state,
    task,
    block,
    field,
    option,
    file,
    files,
    read,
    group,
    more,
    submit,
    refresh,
    shorten,
    call,
    save,
    route,
  } = ui;
  const request = (operation, data = {}) =>
    call("diagnostic", { operation, ...data });
  const handlers = {},
    history = {},
    outputs = {},
    pickers = {};
  function output(key) {
    const out = block(task(key), "signalOutput");
    out.tabIndex = -1;
    outputs[key] = out;
    return out;
  }
  async function select(k, item) {
    if (pickers[k]) pickers[k].value = item.id;
    await handlers[k](item);
    const out = outputs[k];
    out.focus({ preventScroll: true });
    out.scrollIntoView({ block: "start" });
    return "Stored " + shorten(item.id) + " · " + item.stamp;
  }
  async function perform(k, op, data) {
    try {
      const item = await request(op, data);
      await refresh();
      return await select(k, item);
    } catch (e) {
      if (op === "reveal") await refresh();
      throw e;
    }
  }
  function stored(k, kinds) {
    const box = block(task(k), "savedStudy");
    const list = field(box, k + "-saved", "Saved evidence", "", []);
    history[k] = kinds;
    pickers[k] = list;
    box.append(
      submit(
        "Open saved",
        async () => {
          if (!list.value) throw Error("Select a saved record.");
          return select(k, await request("load", { id: list.value }));
        },
        k + "-restore",
      ),
    );
  }
  for (const k of ["field", "source", "challenge", "coincidences"]) {
    task(k).classList.add("signalPage", "diagnostic");
    task(k).append(node("p", ui.pages[k].question, "studyQuestion"));
  }
  state.republish.set("diagnostics", () => {
    for (const [k, types] of Object.entries(history)) {
      const list = pickers[k],
        parent = list.parentElement.parentElement;
      const old = list.value;
      list.replaceChildren();
      for (const r of state.diagnostics.records)
        if (types.includes(r.kind))
          option(
            list,
            r.id,
            (r.kind === "comparison" ? shorten(r.label) : r.label) +
              " · " +
              r.kind +
              " / " +
              shorten(r.id),
          );
      parent.hidden = !list.options.length;
      if ([...list.options].some((a) => a.value === old)) list.value = old;
    }
  });
  async function attachments(manifest, other) {
    const chosen = [...other.files];
    if (
      [...chosen, ...manifest.files].reduce((a, f) => a + f.size, 0) >
      34 * 1024 ** 2
    )
      throw Error("Use the terminal for larger inputs.");
    const bytes = chosen.length ? await files(other.id) : [];
    return {
      manifest: await read(manifest.files[0]),
      files: chosen.map((f, i) => ({ name: f.name, file: bytes[i] })),
    };
  }
  function sourceFiles(k, op, title, info) {
    const section = more(task(k), title);
    section.append(
      node("p", info + " Use plain file names. Select up to 34 MiB in total."),
    );
    const manifest = file(section, k + "-manifest", "Study · JSON", ".json");
    const other = file(
      section,
      k + "-attachments",
      "Referenced files",
      ".fits,.fit,.json",
      true,
    );
    section.append(
      submit(
        "Analyse selected files",
        async () => {
          return perform(k, op, await attachments(manifest, other));
        },
        k + "-read",
      ),
    );
  }
  function report(out, item, view, data) {
    const inspect = button(
      "Inspect full report",
      () => {
        cancelOpening();
        openReport(
          view,
          item.label + " · " + shorten(item.id),
          JSON.stringify(data).replaceAll("<", "\\u003c"),
          null,
        );
      },
      "bright",
    );
    const download = submit("Save private record", async () => {
      const copy = await request("export", { id: item.id });
      save(view + "-record.json", copy.file, true);
      return "Download requested. Keep this record and its inputs private.";
    });
    out.append(group(...(data ? [inspect] : []), download));
    const details = more(out, "Source and computation · " + shorten(item.id));
    ui.facts(details, [
      ["Stored", item.stamp],
      ["Record", item.id],
      ["Parent", item.parent || "Original"],
      ["Engine", item.engine.implementation],
    ]);
    details.append(
      node(
        "p",
        "An export can contain observation files and private assumptions. Keep the complete workspace for related records.",
      ),
    );
  }
  const api = {
    ...ui,
    ...signalPlots(ui),
    request,
    perform,
    attachments,
    pickers,
    handlers,
    stored,
    sourceFiles,
    output,
    report,
  };
  detectorViews(api);
  sharedClocks(api);
  predictions(api);
  validationViews(api);
}

function sharedClocks(s) {
  const {
    task,
    block,
    field,
    stored,
    sourceFiles,
    handlers,
    output,
    submit,
    group,
    perform,
    draw,
    fmt,
    track,
    more,
    table,
    report,
    route,
  } = s;
  const key = "coincidences",
    page = task(key);
  stored(key, ["signals"]);
  page.append(
    group(
      submit(
        "Compare two detectors",
        () => perform(key, "signals", { example: "detectors" }),
        "fieldSignals",
        true,
      ),
      button("Aperture and pixels", () => route("field")),
    ),
  );
  sourceFiles(
    key,
    "signals",
    "Open a field study",
    "Select a signals study, its prepared observations and telemetry or matching native FITS files.",
  );
  const out = output(key);
  handlers[key] = (item) => {
    const d = item.result;
    out.replaceChildren(
      node("h2", "Detector time"),
      node(
        "p",
        d.status +
          " · " +
          d.settings.bin_minutes +
          " min bins · " +
          d.trials +
          " shifted trials",
      ),
    );
    if (d.detectors.length) {
      const plate = block(out, "instrument");
      const det = field(
        plate,
        "detectorChoice",
        "Camera and CCD",
        "0",
        d.detectors.map((q, i) => [String(i), q.detector]),
      );
      const show = block(plate, "");
      function paint() {
        show.replaceChildren();
        const t = d.detectors[+det.value];
        const n = t.votes.length;
        const { text, line, box, pick } = draw(
          show,
          "Independent sky groups with detector warnings compared with observed groups in each time bin",
          192,
        );
        const max = Math.max(1, ...t.observed),
          x = (i) => 50 + (i * 740) / n;
        text(50, 21, "Sky groups · " + max + " maximum observed");
        text(
          790,
          21,
          t.corrected ? "Acquisition time" : "Barycentric proxy",
          "end",
        );
        line(50, 151, 790, 151);
        for (let i = 0; i < n; i++) {
          const h = (t.observed[i] * 112) / max;
          if (h) box(x(i), 151 - h, 740 / n, h, "sampled");
          if (t.votes[i])
            box(
              x(i),
              151 - (t.votes[i] * 112) / max,
              740 / n,
              (t.votes[i] * 112) / max,
              "trigger",
            );
        }
        text(50, 180, "0 d");
        text(790, 180, fmt(d.settings.span, 5) + " d", "end");
        const probe = line(0, 29, 0, 158, "hairline");
        const slider = track(
          show,
          "Inspect time bin",
          n,
          "detectorBin",
          t.peak ?? 0,
          change,
        );
        const reading = block(show, "nativeReading");
        function change(i) {
          probe.setAttribute("x1", x(i + 0.5));
          probe.setAttribute("x2", x(i + 0.5));
          const from = i * d.settings.bin_minutes;
          reading.textContent =
            "Bin " +
            i +
            " · " +
            from +
            "–" +
            (from + d.settings.bin_minutes) +
            " min from " +
            d.settings.start_jd +
            " JD · " +
            t.votes[i] +
            " triggered / " +
            t.observed[i] +
            " observed";
          const causes = Object.entries(t.causes)
            .filter(([, counts]) => counts[i])
            .map(([key, counts]) => key + " " + counts[i]);
          if (causes.length) reading.textContent += " · " + causes.join(" / ");
          slider.value = i;
          slider.setAttribute("aria-valuetext", reading.textContent);
        }
        change(t.peak ?? 0);
        pick((u) =>
          change(
            Math.max(0, Math.min(n - 1, Math.floor(((u - 50) * n) / 740))),
          ),
        );
        show.append(
          node(
            "p",
            "Pale bars show observed groups. Solid marks show groups with a warning. Nearby apertures share one vote. Peak rank " +
              fmt(t.tail?.rank, 5) +
              ". No signals removed.",
            "keyline",
          ),
        );
        const members = more(show, "Independent sky groups");
        table(
          members,
          "Detector groups",
          ["Representative", "Contributing stars"],
          Object.entries(t.cells).map(([k, a]) => [k, a.join(" · ")]),
        );
      }
      det.onchange = paint;
      paint();
    } else out.append(node("p", "No detector exposures supplied."));
    out.append(
      node("h2", "Clock comparison"),
      node(
        "p",
        "Match periods and epochs in barycentric time. A spatial neighbour or a shared detector row alone cannot identify the source.",
      ),
    );
    const pairs = d.links.pairs;
    if (pairs.length) {
      const choice = field(
        out,
        "clockPair",
        "Compare signals",
        "0",
        pairs.map((p, i) => [
          String(i),
          p.fast + " / " + p.slow + " · " + p.state,
        ]),
      );
      const panel = block(out, "instrument");
      function compare() {
        const pair = pairs[+choice.value];
        const clocks = [pair.fast, pair.slow].map((id) =>
          d.clocks.find((c) => c.id === id),
        );
        panel.replaceChildren(
          node("h3", pair.state + " · " + fmt(pair.arcsec, 2) + " arcsec"),
        );
        const { line, box, text } = draw(
          panel,
          "Predicted conjunctions of both clocks across the same barycentric days",
          202,
        );
        const span = d.settings.span,
          x = (t) => 52 + (t / span) * 735;
        for (const [i, c] of clocks.entries()) {
          const y = 57 + i * 78;
          text(52, y - 24, c.id + "   " + fmt(c.period_days, 6) + " d");
          line(52, y, 787, y);
          const k0 = Math.ceil(-c.day / c.period_days),
            k1 = Math.floor((span - c.day) / c.period_days);
          for (
            let k = k0;
            k <= k1;
            k += Math.max(1, Math.ceil((k1 - k0 + 1) / 4000))
          ) {
            const u = x(c.day + c.period_days * k);
            if (k1 - k0 >= 4000) break;
            box(u - 1.6, y - 13, 3.2, 26, i ? "rivalBar" : "epoch");
          }
          if (k1 - k0 >= 4000)
            text(440, y - 8, "Too dense for the plot", "middle");
        }
        text(52, 183, d.settings.start_jd + " JD TDB");
        text(787, 183, d.settings.end_jd + " JD TDB", "end");
        panel.append(
          node(
            "p",
            pair.matched +
              " of " +
              pair.predicted +
              " predicted matches · " +
              pair.common.length +
              " measured cycle pairs · " +
              (pair.worst
                ? "largest tested offset " +
                  fmt(pair.worst.offset_min, 4) +
                  " min"
                : "offset unavailable"),
          ),
        );
        panel.append(
          node(
            "p",
            "Chance alignment remains possible. The two lanes show predictions. They do not establish measured support.",
            "keyline",
          ),
        );
        table(
          panel,
          "Clock sources",
          ["Signal", "Target", "Epoch · JD TDB", "Origin"],
          clocks.map((c) => [
            c.id,
            c.target,
            c.epoch,
            c.known ? c.source + " · " + c.captured : "Study",
          ]),
        );
        if (pair.axes.length)
          table(
            panel,
            "Detector geometry",
            ["Detector", "Column Δ", "Row Δ"],
            pair.axes.map((q) => [q.detector, q.column_delta, q.row_delta]),
          );
        const events = d.visits.filter((v) =>
          clocks.some((c) => c.id === v.id),
        );
        const rows = more(
          panel,
          "Exposure support and warnings · " + events.length + " visits",
        );
        if (events.length)
          table(
            rows,
            "Exposure support",
            ["Signal", "Cycle", "Detector", "Cadences", "Warnings", "Evidence"],
            events.map((v) => [
              v.id,
              v.cycle,
              v.detector,
              v.event?.cadences?.join("–") ?? "—",
              v.votes,
              v.state,
            ]),
          );
        else rows.append(node("p", "No measured exposures for this pair."));
      }
      choice.onchange = compare;
      compare();
    } else out.append(node("p", "No pairs to compare."));
    report(out, item, "signals", d);
  };
}
