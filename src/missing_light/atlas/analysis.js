function analyses(ui) {
  const {
    state,
    task,
    group,
    call,
    field,
    decimal,
    get,
    submit,
    block,
    table,
    chart,
    facts,
    more,
    shorten,
    save,
    need,
    sourceLabel,
    refresh,
    option,
    route,
  } = ui;
  function result(panel, record) {
    if (state.signals.owns(record.kind))
      return state.signals.history(panel, record);
    const d = record.result;
    panel.replaceChildren();
    panel.append(
      node("h2", d.metadata.target + " · " + d.metadata.observation),
      node(
        "p",
        "Revision " + shorten(record.parent) + " · Run " + shorten(record.id),
      ),
    );
    if (record.kind === "baseline") {
      const rows = d.rows.filter((r) => r.day !== null);
      const values = rows.filter((r) => r.segment !== null).map((r) => r.flux);
      const lower = values.reduce((a, b) => Math.min(a, b), Infinity),
        upper = values.reduce((a, b) => Math.max(a, b), -Infinity);
      const svg = chart(
        panel,
        "Original flux and segment-local baseline on one time scale",
        800,
        244,
      );
      const X = (r) => 42 + (724 * r.day) / Math.max(rows.at(-1).day, 1e-12);
      const Y = (v) => 197 - ((v - lower) * 155) / (upper - lower || 1);
      for (const y of [42, 120, 197])
        svg("line", { x1: 42, x2: 766, y1: y, y2: y, class: "reticle" });
      svg(
        "text",
        { x: 42, y: 22 },
        upper.toPrecision(6) + " " + d.metadata.flux_unit,
      );
      svg("text", { x: 42, y: 228 }, lower.toPrecision(6));
      svg(
        "text",
        { x: 766, y: 228, "text-anchor": "end" },
        rows.at(-1).day.toPrecision(5) + " d from first time",
      );
      // Preserve short dips and peaks at high density, including gap-edge samples.
      const dense = rows.length > 2000;
      const bins = new Map();
      for (const r of rows) {
        const key = Math.floor(X(r));
        const b = bins.get(key) || {};
        if (r.segment === null) b.rejected = r;
        else {
          if (!b.low || b.low.flux > r.flux) b.low = r;
          if (!b.high || b.high.flux < r.flux) b.high = r;
        }
        bins.set(key, b);
      }
      const dots = dense
        ? new Set([...bins.values()].flatMap((b) => Object.values(b)))
        : rows;
      for (const r of dots) {
        if (r.segment === null) {
          svg("text", { x: X(r), y: 210 }, "×");
          continue;
        }
        svg("circle", { cx: X(r), cy: Y(r.flux), r: 2.7, class: "recorded" });
      }
      for (const key of ["intact", "positive", "protected"]) {
        let path = "",
          previous;
        for (const r of rows) {
          const fit = r.values[key];
          if (!fit) {
            previous = null;
            continue;
          }
          path +=
            (previous === r.segment ? "L" : "M") +
            X(r).toFixed(2) +
            " " +
            Y(fit.baseline).toFixed(2);
          previous = r.segment;
        }
        if (path) svg("path", { d: path, class: "fit " + key });
      }
      panel.append(
        node(
          "p",
          "Points · usable flux. Crosses · rejected rows with times. Solid · intact. Dashes · positive mask. Dots · protected." +
            (dense
              ? " Markers show flux extremes and rejection by horizontal bin. Full rows in the reader."
              : ""),
        ),
      );
      facts(panel, [
        ["Segments", d.segments],
        ["Eligible rows", d.usable],
        ["At an edge", rows.filter((r) => r.edge).length],
        ["Shared event samples", d.common],
        ["Window", d.settings.window_hours + " h · " + d.settings.method],
      ]);
      table(
        panel,
        "Fit support",
        ["Reduction", "Unsupported", "Conditional loss · ppm"],
        d.stages.map((k) => [
          k,
          d.unsupported[k],
          d.loss_ppm[k]?.toFixed(2) ?? "Unavailable",
        ]),
      );
    } else {
      facts(panel, [
        ["Usable times", d.time.length],
        ["White scatter", d.white_ppm.toFixed(2) + " ppm"],
        ["Comparison", d.summary?.status || "Conditional search"],
      ]);
      panel.append(
        node(
          "p",
          "Check aliases and flare contamination in the full reader before interpreting a period.",
        ),
      );
    }
    const action = button(
      "Inspect full comparison",
      () => {
        cancelOpening();
        openReport(
          record.kind,
          d.metadata.target + " · " + shorten(record.id),
          JSON.stringify(d).replaceAll("<", "\\u003c"),
          null,
        );
      },
      "bright",
    );
    if (!panel.closest("#task-reproduce")) action.id = "inspect-" + record.kind;
    panel.append(
      group(
        action,
        button("Run record", () => save(record.kind + ".json", record)),
        button("Replay", () => {
          pick.value = record.id;
          receipt.replaceChildren();
          route("reproduce");
        }),
      ),
    );
  }
  function pickSources(parent, title, id) {
    const list = more(parent, title);
    const contents = block(list, "checks");
    contents.id = id;
    state.republish.set(id, () => {
      const before = new Set(chosen(id));
      contents.replaceChildren();
      for (const s of state.data.sources.filter(
        (r) => r.ready && r.id !== state.parent,
      )) {
        const b = field(contents, id + s.id, sourceLabel(s), s.id, "checkbox");
        b.checked = before.has(s.id);
      }
      if (!contents.childElementCount)
        contents.append(node("p", "Save another compatible revision first."));
    });
  }
  function chosen(id) {
    return [...$(id).querySelectorAll("input:checked")].map((i) => i.value);
  }
  for (const key of ["baseline", "variability"]) {
    const pane = task(key),
      base = key === "baseline",
      id = (k) => key + "-" + k;
    pane.append(
      node(
        "p",
        base
          ? "Keep the original flux fixed while testing different fits. A gap starts a new segment."
          : "Test support at a time separation before interpreting a period. Excluded rows stay in the source ledger.",
      ),
    );
    if (!base) {
      const strip = block(pane, "block");
      strip.append(node("h3", "Pair support"));
      const inputs = block(strip, "cluster");
      field(inputs, "lagSize", "Lag · cadence slots", "1", "number");
      const outcome = node("div");
      inputs.oninput = () => outcome.replaceChildren();
      inputs.append(
        submit(
          "Count pairs",
          async () => {
            const data = await call("lag", {
              parent: need(),
              count: decimal("lagSize"),
            });
            outcome.replaceChildren();
            facts(outcome, [
              ["Pairs", data.pairs],
              ["Separation", data.seconds + " ± " + data.tolerance_s + " s"],
              [
                "Median |Δ flux|",
                data.median_absolute_difference ??
                  "Unavailable · no supported pair",
              ],
            ]);
          },
          "lagQuery",
        ),
      );
      strip.append(
        outcome,
        node(
          "p",
          "Pairs must agree in cadence and elapsed time. This descriptive difference cannot establish rotation.",
        ),
      );
      state.republish.set("lag", () => outcome.replaceChildren());
    }
    const form = block(pane, "block");
    const inputs = block(form);
    field(inputs, id("gap"), "Gap threshold · h", "0.5", "number");
    if (base) {
      field(inputs, id("method"), "Estimator", "biweight", [
        "biweight",
        "median",
        "spline",
      ]);
      field(inputs, id("window"), "Fit window · h", "6", "number");
      field(inputs, id("breaks"), "Break before cadences · comma separated");
    } else {
      field(inputs, id("exposure"), "Exposure · s", "", "number");
      field(inputs, id("periods"), "Trial periods · days", "0.4, 0.5, 0.6");
      field(inputs, id("min"), "Rotation minimum · days", "0.3", "number");
      field(inputs, id("max"), "Rotation maximum · days", "30", "number");
      pickSources(form, "Reference stars", "references");
      pickSources(form, "Holdout stars", "holdouts");
    }
    const mask = block(form);
    field(
      mask,
      id("duration"),
      base ? "Protected duration · h" : "Trial duration · h",
      "1.2",
    );
    field(mask, id("epoch"), "Optional epoch · BTJD");
    field(mask, id("period"), "Optional period · days");
    const panel = node("div", null, "output");
    const stale = () => {
      panel.replaceChildren();
    };
    form.oninput = stale;
    let lastParent = "";
    state.republish.set(key, () => {
      if (state.parent !== lastParent) stale();
      lastParent = state.parent;
    });
    pane.append(
      submit(
        base ? "Compare reductions" : "Inspect variability",
        async () => {
          const parent = need();
          const params = {
            gap: decimal(id("gap")),
            epoch: get(id("epoch")).trim(),
            period: get(id("period")).trim(),
            duration: get(id("duration")).trim(),
          };
          if (!!params.epoch !== !!params.period)
            throw Error("Give both epoch and period or clear both.");
          if (base)
            Object.assign(params, {
              method: get(id("method")),
              window: decimal(id("window")),
              breaks: get(id("breaks"))
                .split(",")
                .map((s) => s.trim())
                .filter(Boolean)
                .map(Number),
            });
          else
            Object.assign(params, {
              exposure: decimal(id("exposure")),
              low: decimal(id("min")),
              high: decimal(id("max")),
              references: chosen("references"),
              holdouts: chosen("holdouts"),
              grid: {
                periods: get(id("periods")).split(",").map(Number),
                hours: decimal(id("duration")),
                capacity: 10,
                threshold: 7,
              },
            });
          const record = await call("analyse", { parent, kind: key, params });
          await refresh();
          result(panel, record);
          panel.scrollIntoView({ block: "start" });
          return "Saved as a separate run.";
        },
        id("run"),
        true,
      ),
      panel,
    );
  }
  const history = task("history");
  history.append(
    node(
      "p",
      "Write against a specific revision. A saved draft stays here until you deliberately attach it.",
    ),
  );
  const editor = block(history, "block");
  const parentText = node("p");
  editor.append(parentText);
  field(editor, "observerName", "Author");
  field(editor, "commentary", "Research note", "", "textarea");
  let draft = null;
  const timeline = block(history, "output");
  const clear = () => {
    draft = null;
    $("commentary").value = "";
    parentText.textContent = "";
  };
  function notice() {
    parentText.textContent = draft
      ? (draft.id ? "Draft " + draft.id : "Unsaved draft") +
        " · parent " +
        shorten(draft.parent) +
        (draft.parent !== state.parent
          ? " · Selection changed. Return to the parent before attaching."
          : draft.head !== state.data.head
            ? " · A newer revision exists. Reopen this draft to confirm."
            : "")
      : "Selected revision · " +
        (state.parent ? shorten(state.parent) : "Choose a revision");
  }
  editor.oninput = () => {
    if (!draft && state.parent) {
      draft = { id: null, parent: state.parent, head: state.data.head };
      notice();
    }
  };
  const body = () => ({
    parent: draft?.parent || need(),
    author: get("observerName"),
    body: get("commentary"),
  });
  editor.append(
    group(
      submit(
        "Save draft",
        async () => {
          const input = body();
          const stored = await call("draft", input);
          draft = stored;
          await refresh();
          return "Draft preserved.";
        },
        "draftNote",
        true,
      ),
      submit(
        "Attach to parent",
        async () => {
          if (!draft?.id) throw Error("Save the current draft first.");
          await call("attach", {
            ...body(),
            draft: draft.id,
            head: draft.head,
            selection: need(),
          });
          clear();
          await refresh();
          return "Attached to the selected revision.";
        },
        "attachNote",
      ),
      button("New note", () => {
        if (
          get("commentary") &&
          !confirm("Clear this editor? Saved drafts remain available.")
        )
          return;
        clear();
        notice();
      }),
    ),
  );
  state.republish.set("notes", () => {
    notice();
    timeline.replaceChildren();
    timeline.append(node("h2", "Evidence history"));
    for (const n of state.data.notes.filter((n) => n.state !== "used")) {
      const item = block(timeline, "entry");
      item.append(
        node("strong", n.author + " · " + n.state),
        node("p", n.stamp + " · " + shorten(n.parent)),
        node("div", n.body, "noteBody"),
      );
      if (n.state === "draft")
        item.append(
          button("Review draft", () => {
            if (
              get("commentary") &&
              get("commentary") !== n.body &&
              !confirm("Replace the current text with this saved draft?")
            )
              return;
            draft = { ...n, head: state.data.head };
            $("observerName").value = n.author;
            $("commentary").value = n.body;
            notice();
            $("commentary").focus();
          }),
        );
    }
    if (!state.data.notes.length) timeline.append(node("p", "No notes yet."));
  });
  addEventListener("beforeunload", (e) => {
    if (
      get("commentary") &&
      !state.data.notes.some(
        (n) =>
          n.body === get("commentary") &&
          n.parent === draft?.parent &&
          n.author === get("observerName"),
      )
    ) {
      e.preventDefault();
      e.returnValue = true;
    }
  });
  const replay = task("reproduce");
  replay.append(
    node(
      "p",
      "Reopen a saved calculation, or repeat its saved settings and compare scientific values. Profiling times are excluded.",
    ),
  );
  const pick = field(replay, "savedRun", "Analysis run", "", []);
  const receipt = node("div", null, "output");
  state.republish.set("runs", () => {
    const id = pick.value;
    pick.replaceChildren();
    for (const r of state.data.runs)
      option(
        pick,
        r.id,
        r.kind +
          " · " +
          r.stamp +
          " / " +
          shorten(r.parent) +
          " / " +
          shorten(r.id),
      );
    if (state.data.runs.some((r) => r.id === id)) pick.value = id;
    receipt.replaceChildren();
  });
  pick.onchange = () => receipt.replaceChildren();
  async function recall(check) {
    if (!pick.value) throw Error("Save an analysis first.");
    receipt.replaceChildren();
    const d = await call(check ? "replay" : "record", { id: pick.value });
    receipt.append(node("h2", d.comparison || "Historical result"));
    const meta = more(receipt, "Provenance · " + shorten(d.parent));
    meta.open = true;
    facts(meta, [
      ["Original revision", d.parent],
      [
        "Settings",
        JSON.stringify(d.params, (k, v) =>
          k === "model" || k === "file" ? "Stored with run" : v,
        ),
      ],
      ...Object.entries(d.engine).map(([k, v]) => [
        k,
        d.current && d.current[k] !== v ? v + " → " + d.current[k] : v,
      ]),
    ]);
    if (d.difference) {
      const change = d.difference;
      receipt.append(
        node("h3", "First difference"),
        node(
          "p",
          "The saved run is unchanged. Review the discrepancy before using either result.",
          "caution",
        ),
      );
      facts(receipt, [
        ["Field", change.field],
        ["Saved", change.saved],
        ["Replay", change.replay],
      ]);
      if (state.signals.owns(d.kind))
        receipt.append(
          button("Inspect replay", () => state.signals.inspectReplay(d)),
        );
      receipt.append(node("h3", "Saved calculation"));
    }
    result(block(receipt, "block"), d);
  }
  replay.append(
    group(
      submit("Open record", () => recall(false), "openRecord"),
      submit("Replay and compare", () => recall(true), "replayRun", true),
    ),
    receipt,
  );
}
