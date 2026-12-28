function signalDesk(ui) {
  const {
    state,
    block,
    task,
    group,
    field,
    decimal,
    more,
    option,
    submit,
    need,
    call,
    refresh,
    sourceLabel,
    shorten,
    get,
    route,
    save,
    status,
  } = ui;
  const home = {
    periodic: "search",
    transit: "search",
    sparse: "sparse",
    events: "sparse",
    contacts: "measure",
    physical: "fit",
    vet: "discrimination",
  };
  const names = [
    "search",
    "fold",
    "sparse",
    "measure",
    "fit",
    "discrimination",
  ];
  const shared = block(task("search"), "signalSettings");
  const studio = more(shared, "Visits and search settings");
  const visits = more(studio, "Combine additional visits of this target");
  const options = block(studio);
  const controls = [
    ["lo", "Shortest period · d", 1.4],
    ["hi", "Longest period · d", 3.9],
    ["widths", "Durations · h", "2, 2.7, 3"],
    ["score", "Score threshold", 7],
    ["small", "Shallow depth · ppm", 700],
    ["large", "Deep depth · ppm", 15000],
    ["rho0", "Lower density · g/cm³", 0.2],
    ["rho1", "Upper density · g/cm³", 4],
    ["drift", "Drift fraction · 0.01–0.25", 0.2],
    ["sigma", "Override uncertainty · ppm", ""],
  ];
  for (const [k, label, value] of controls)
    field(
      options,
      "scan-" + k,
      label,
      value,
      k === "widths" ? "text" : "number",
    );
  studio.append(
    node(
      "p",
      "Row errors are converted to ppm using each visit’s median flux. An override assigns the same uncertainty to every row. Each visit needs a single integration width. Density guides the search spacing. Trial durations do not measure contact times.",
    ),
  );
  const reset = button("Restore search defaults", () => {
    for (const [k, , v] of controls) $("scan-" + k).value = v;
    for (const b of visits.querySelectorAll("input")) b.checked = false;
    clear();
    summary();
  });
  studio.append(reset);
  const exp = more(shared, "Simulated observations");
  // Schematic preview of the simulated observing window, independent of any fit.
  const sketch = graphic(
    "svg",
    {
      class: "simPreview signalArt",
      role: "img",
      "aria-label":
        "Simulated schedule. Dips at days 1 and 7.4 with no observations near day 4.2.",
      viewBox: "0 0 540 100",
    },
    exp,
  );
  const x = (d) => 20 + (d * 500) / 8.4;
  for (const [start, end] of [
    [0, 3.88],
    [4.52, 8.4],
  ]) {
    graphic(
      "rect",
      {
        x: x(start),
        y: 53,
        width: x(end) - x(start),
        height: 3,
        class: "observed",
      },
      sketch,
    );
  }
  for (const day of [1, 4.2, 7.4]) {
    const u = x(day);
    graphic(
      "path",
      {
        d: "M" + (u - 27) + " 20 h18 c7 0 0 19 9 19 s2 -19 9 -19 h18",
        class: day === 4.2 ? "contactMark" : "marker",
        fill: "none",
      },
      sketch,
    );
    graphic(
      "circle",
      { cx: u, cy: 54, r: 5, class: day === 4.2 ? "emptyEpoch" : "anchor" },
      sketch,
    );
    graphic(
      "text",
      { x: u, y: 84, "text-anchor": "middle" },
      sketch,
    ).textContent = day === 4.2 ? "4.2 d · gap" : day + " d";
  }
  exp.append(
    node(
      "p",
      "Simulated schedule · Schematic dips every 3.2 days. The middle crossing falls in a gap. Save the series or a separate truncated visit to inspect the actual exposures. Injected epoch 2457001 JD TDB, radius ratio 0.09.",
    ),
  );
  const outputs = {},
    render = {},
    focus = { key: "", a: 0, b: 1 };
  const records = {};
  const actions = {};
  for (const name of names) {
    const pane = task(name);
    pane.classList.add("signalPage");
    actions[name] = block(pane, "signalActions");
    const out = block(pane, "signalOutput");
    out.tabIndex = -1;
    outputs[name] = out;
  }
  const summaryText = node("p", null, "rangeSummary");
  shared.prepend(summaryText);
  const readNum = (k) => decimal("scan-" + k);
  const selected = () =>
    [...visits.querySelectorAll("input:checked")].map((b) => b.value);
  function specification() {
    const grid = {
      period_days: [readNum("lo"), readNum("hi")],
      duration_hours: get("scan-widths")
        .split(",")
        .map((v) => Number(v.trim())),
      threshold: readNum("score"),
      depth_ppm: [readNum("small"), readNum("large")],
      density_g_cm3: [readNum("rho0"), readNum("rho1")],
      drift_fraction: readNum("drift"),
    };
    return {
      visits: selected(),
      grid,
      sigma: get("scan-sigma") ? readNum("sigma") : null,
    };
  }
  function summary() {
    const parent = state.data.sources.find((s) => s.id === state.parent);
    summaryText.textContent = parent
      ? parent.target +
        " · " +
        (1 + selected().length) +
        " visit" +
        (selected().length ? "s" : "") +
        " · " +
        get("scan-lo") +
        "–" +
        get("scan-hi") +
        " d · " +
        get("scan-widths") +
        " h"
      : "Select a saved observation above, import one or use a simulation.";
    exp.open = !parent;
  }
  let lastParent = "";
  function clear(reset = true) {
    for (const k in records) delete records[k];
    Object.assign(focus, { a: 0, b: 1, key: "", gap: null });
    for (const out of Object.values(outputs)) out.replaceChildren();
    if (reset) render.reset();
    else render.sync();
    if (render.fold) render.fold();
  }
  studio.oninput = () => {
    clear(false);
    summary();
  };
  state.republish.set("signals", () => {
    const changed = lastParent !== state.parent;
    const before = changed ? [] : selected();
    lastParent = state.parent;
    const target = state.data.sources.find(
      (s) => s.id === state.parent,
    )?.target;
    visits
      .querySelectorAll(":scope > :not(summary)")
      .forEach((n) => n.remove());
    for (const s of state.data.sources)
      if (s.id !== state.parent && s.ready && s.target === target) {
        field(
          visits,
          "visit-" + s.id,
          sourceLabel(s),
          s.id,
          "checkbox",
        ).checked = before.includes(s.id);
      }
    if (!visits.querySelector("input"))
      visits.append(node("p", "No other prepared visit for this target."));
    if (changed) clear();
    summary();
  });
  async function example(partial) {
    const ex = await call("transit_example", { partial });
    state.parent = ex.id;
    await refresh();
    for (const [k, , v] of controls) $("scan-" + k).value = v;
    for (const b of visits.querySelectorAll("input")) b.checked = false;
    clear();
    summary();
    render.example();
    return (
      (ex.saved ? "Simulation saved. " : "Simulation reopened. ") +
      "The injected clock is available as a manual trial."
    );
  }
  exp.append(
    group(
      submit(
        "Save two dips and a gap",
        () => example(false),
        "signal-example",
        true,
      ),
      submit("Save truncated dip", () => example(true), "signal-partial"),
      button("Import a visit", () => route("intake")),
    ),
  );
  function inspect(record, replay = false) {
    cancelOpening();
    const d = replay ? record.recomputed : record.result;
    openReport(
      record.kind,
      d.target + (replay ? " · Replay of " : " · ") + shorten(record.id),
      JSON.stringify(d).replaceAll("<", "\\u003c"),
      null,
    );
  }
  function report(out, record) {
    out.append(
      group(
        button("Inspect full report", () => inspect(record), "bright"),
        submit("Save run JSON", async () => {
          const data = await call("run_file", { id: record.id });
          save(record.kind + "-run.json", data.file, true);
          return "Private run downloaded on request. Keep any attached profiles and models private.";
        }),
        button("Reproduce", () => {
          $("savedRun").value = record.id;
          $("savedRun").dispatchEvent(new Event("change"));
          route("reproduce");
        }),
      ),
    );
    const meta = more(
      out,
      "Run " + shorten(record.id) + " · inputs and settings",
    );
    meta.append(node("p", record.stamp + " · " + record.result.target));
    const cfg = record.params;
    ui.facts(meta, [
      ["Source", [record.parent, ...cfg.visits].join(" · ")],
      ["Previous run", cfg.link?.run || cfg.forecast || "None"],
      [
        "Settings",
        JSON.stringify(cfg, (k, v) =>
          k === "model" || k === "file" ? "Stored in run" : v,
        ),
      ],
      ["Run", record.id],
    ]);
  }
  function history(panel, record) {
    if (record.kind === "vet") return render.vet(record, panel);
    panel.append(
      node("h2", record.result.target),
      node("p", record.result.status || "Experimental comparison"),
    );
    if (record.kind === "events") panel.append(warning());
    report(panel, record);
    if (["periodic", "transit"].includes(record.kind))
      panel.append(
        submit(
          "Restore saved search",
          async () => {
            const cfg = record.params,
              g = cfg.grid;
            state.parent = record.parent;
            await refresh();
            const vals = [
              ...g.period_days,
              g.duration_hours.join(", "),
              g.threshold,
              ...g.depth_ppm,
              ...g.density_g_cm3,
              g.drift_fraction,
              cfg.sigma ?? "",
            ];
            controls.forEach(([k], i) => ($("scan-" + k).value = vals[i]));
            for (const b of visits.querySelectorAll("input"))
              b.checked = cfg.visits.includes(b.value);
            clear();
            summary();
            present(record);
            return "Search restored. Open Period search to inspect it.";
          },
          "restoreSignal",
        ),
      );
  }
  function warning() {
    return node(
      "p",
      "Experimental transfer limit · Both searches recovered only 3 of 48 shifted events. Joint intervals covered 92 of 112 ordinary matches. Inspect individual samples and physical refits before using any learned estimate.",
      "caution",
    );
  }
  function present(record) {
    const k = record.kind;
    records[k] = record;
    if (k === "periodic") {
      focus.a =
        record.params.cell == null ? 0 : record.result.alternatives.length - 1;
      const rivals = record.result.alternatives;
      const tied = rivals.findIndex(
        (c, i) => i > 0 && Math.abs(c.score - rivals[0].score) < 1e-7,
      );
      focus.b = focus.a === 0 ? (tied > 0 ? tied : 1) : 0;
      focus.gap = null;
      render.periodic();
      render.fold();
      render.sync();
    } else render[k](record);
  }
  async function run(kind, extra = {}) {
    const params = { ...specification(), ...extra };
    status("Computing " + home[kind] + " on the selected evidence…");
    const record = await call("analyse", { parent: need(), kind, params });
    await refresh();
    present(record);
    const out = outputs[home[kind]];
    out.focus({ preventScroll: true });
    out.scrollIntoView({ block: "start" });
    return "Saved " + shorten(record.id) + " · " + record.result.target;
  }
  const api = {
    ...ui,
    ...signalPlots(ui),
    actions,
    outputs,
    render,
    records,
    focus,
    report,
    warning,
    run,
  };
  signalSearch(api);
  signalFit(api);
  competingTests(api);
  clear();
  return {
    owns: (k) => Object.hasOwn(home, k),
    history,
    inspectReplay: (record) => inspect(record, true),
    enter(k) {
      if (!names.includes(k)) return;
      if (
        k === "fold" &&
        records.periodic &&
        focus.key &&
        focus.foldKey !== focus.key
      )
        render.fold();
      task(k).prepend(shared);
      shared.hidden = k === "fold" && !!records.periodic;
      summary();
    },
  };
}
