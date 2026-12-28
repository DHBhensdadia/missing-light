function signalSearch(s) {
  const {
    actions,
    outputs,
    render,
    records,
    focus,
    run,
    report,
    block,
    submit,
    group,
    field,
    route,
    fmt,
    pct,
    draw,
    track,
    scale,
    span,
    nearest,
    more,
    table,
    warning,
    read,
    file,
    ledger,
    visits,
    key,
  } = s;
  const search = actions.search,
    fold = actions.fold,
    sparse = actions.sparse;
  search.append(
    group(
      submit("Search periods", () => run("periodic"), "scanPeriods", true),
      submit("Compare transit shapes", () => run("transit"), "scanShapes"),
      button("Sparse events →", () => route("sparse")),
    ),
  );
  const method = more(search, "Which search?");
  method.append(
    node(
      "p",
      "Scan two flux levels across trial periods, widths and phase. Compare transit shapes tests limb-darkened profiles, competing signals and guarded residuals. Use a shorter period range if the grid exceeds the local budget.",
    ),
  );
  const caution = () =>
    node(
      "p",
      "Exploratory scores only. In a correlated-noise test 19 or 20 of 24 controls crossed threshold. Formal amplitude intervals covered peak depth in only 13 or 14 of 24 clear recoveries.",
      "caution",
    );
  render.transit = (record) => {
    const d = record.result,
      out = outputs.search;
    out.replaceChildren(
      node("h2", "Shape comparison"),
      node("p", d.status),
      caution(),
    );
    if (d.signals.length)
      table(
        out,
        "Transit shapes",
        ["Period · d", "Template", "Width · h", "Score", "Loss · ppm"],
        d.signals.map((r) => [
          fmt(r.period, 7),
          r.shape,
          fmt(r.hours),
          fmt(r.score, 2),
          fmt(r.depth_ppm, 1),
        ]),
      );
    if (d.later) {
      out.append(
        node("h3", "Later visit · " + d.later.status),
        node(
          "p",
          "Frozen clocks · joint Δχ² " +
            fmt(d.later.joint_delta_chi2, 2) +
            " · " +
            d.later.revision,
        ),
      );
      if (d.later.signals.length)
        table(
          out,
          "Withheld visit",
          ["Clock", "Evidence", "Fixed Δχ²", "Offset scan · h"],
          d.later.signals.map((r, i) => [
            i + 1,
            r.status,
            fmt(r.delta_chi2, 2),
            fmt(r.best_offset_hours, 4),
          ]),
        );
    } else if (d.prediction) {
      const later = field(
        out,
        "forecastVisit",
        "Test the frozen prediction",
        "",
        [
          ["", "Select one later visit"],
          ...s.state.data.sources
            .filter(
              (v) =>
                v.ready &&
                v.target === d.target &&
                v.id !== record.parent &&
                !record.params.visits.includes(v.id),
            )
            .map((v) => [v.id, s.sourceLabel(v)]),
        ],
      );
      out.append(
        submit(
          "Verify frozen prediction",
          () => {
            if (!later.value)
              throw Error(
                "Import a later visit separately and restore this saved comparison from Reproduce a run.",
              );
            return run("transit", { forecast: record.id, later: later.value });
          },
          "checkForecast",
        ),
      );
    }
    if (records.periodic)
      out.append(button("Return to box search", render.periodic));
    report(out, record);
  };
  const label = (a) => a.kind + " · " + fmt(a.period, 7) + " d";
  function choices(d) {
    return d.alternatives.map((a, i) => [String(i), label(a)]);
  }
  function setClock(i) {
    if (i === focus.b) focus.b = focus.a;
    focus.a = i;
    render.fold();
    render.sync();
  }
  render.periodic = () => {
    const record = records.periodic,
      d = record.result,
      out = outputs.search;
    out.replaceChildren();
    const grid = d.grid;
    const plate = block(out, "instrument");
    const heading = block(plate, "row");
    heading.append(
      node("h2", "Trial spectrum"),
      node("span", d.status, "condition"),
    );
    plate.append(
      node(
        "p",
        grid.length.toLocaleString() +
          " periods · " +
          d.phase_trials.toLocaleString() +
          " phase trials · " +
          d.limits.hours.join(" / ") +
          " h",
      ),
    );
    const plot = draw(
      plate,
      "Discrete trial scores and support by period in days",
      336,
    );
    const { text, line, dot, box } = plot,
      X = scale(d.limits.periods, 68, 798);
    const high = Math.max(
      1,
      d.limits.threshold,
      ...grid.map((q) => q.peak?.score || 0),
    );
    const low = Math.min(0, ...grid.map((q) => q.peak?.score || 0));
    const Y = scale([low, high], 213, 35);
    text(68, 18, "Box score");
    text(798, 18, "Trial period · d", "end");
    for (const v of [low, (low + high) / 2, high]) {
      line(68, Y(v), 798, Y(v));
      text(58, Y(v) + 5, fmt(v, 1), "end");
    }
    line(68, Y(d.limits.threshold), 798, Y(d.limits.threshold), "contactMark");
    for (let i = 0; i <= 4; i++) {
      const p =
        d.limits.periods[0] +
        ((d.limits.periods[1] - d.limits.periods[0]) * i) / 4;
      text(X(p), 238, fmt(p, 4), i === 4 ? "end" : i ? "middle" : "start");
    }
    const trackWidth = Math.max(0.7, Math.min(4, 520 / grid.length));
    text(68, 271, "Sampled phases · weakest tested duration");
    line(68, 318, 798, 318);
    grid.forEach((q) => {
      const x = X(q.period);
      if (q.peak) {
        line(x, Y(0), x, Y(q.peak.score), "power");
        dot(x, Y(q.peak.score), 2.1);
      } else line(x, 208, x, 217, "missing");
      const fraction = Math.min(
        ...q.widths.map((w) => w.covered / w.phases),
        1,
      );
      if (q.widths.length)
        box(
          x - trackWidth / 2,
          318 - fraction * 33,
          trackWidth,
          Math.max(0.7, fraction * 33),
          "observed",
        );
    });
    const rule = line(0, 23, 0, 325, "hairline"),
      marker = dot(0, 0, 6, "anchor");
    const first =
      record.params.cell ??
      grid.findIndex((q) => q.period === d.alternatives[0]?.period);
    const slider = track(
      plate,
      "Inspect tested period",
      grid.length,
      "gridStep",
      Math.max(first, 0),
      change,
    );
    const caption = block(plate, "readout");
    const use = submit(
      "Compare this grid peak",
      () =>
        run("periodic", {
          cell: Number(slider.value),
          link: record.params.link,
        }),
      "gridPin",
    );
    const details = more(plate, "Phase support for this trial");
    const body = block(details, "");
    function change(i) {
      const q = grid[i],
        x = X(q.period);
      rule.setAttribute("x1", x);
      rule.setAttribute("x2", x);
      marker.setAttribute("cx", x);
      marker.setAttribute("cy", q.peak ? Y(q.peak.score) : 210);
      slider.value = i;
      slider.setAttribute("aria-valuetext", q.period + " days");
      caption.replaceChildren(
        node("strong", fmt(q.period, 8) + " d"),
        node(
          "span",
          q.peak
            ? fmt(q.peak.score, 2) +
                " score · " +
                fmt(q.peak.hours) +
                " h · " +
                (q.peak.score >= d.limits.threshold ? "above cut" : "below cut")
            : q.hours.length
              ? "Tested · insufficient support"
              : "No width tested",
        ),
      );
      use.hidden = !q.peak;
      body.replaceChildren(
        node(
          "p",
          "Exact period " +
            q.period +
            " d · excluded widths " +
            (q.excluded_hours.join(", ") || "none") +
            " · max drift to next trial " +
            fmt(q.drift_hours, 6) +
            " h",
        ),
      );
      table(
        body,
        "Trial response",
        ["Hours", "Covered", "Sensitive", "Responsive", "Tested"],
        q.widths.map((w) => [
          w.hours,
          w.covered,
          w.sensitive,
          w.responsive,
          w.phases,
        ]),
      );
    }
    plot.pick((x) =>
      change(grid.indexOf(nearest(grid, (q) => Math.abs(X(q.period) - x)))),
    );
    change(Math.max(0, first));
    plate.append(use);
    plate.append(
      node(
        "p",
        "Each point is a tested period. Spaces between trials are untested. Dashed line · cut " +
          d.limits.threshold +
          ". Coverage requires two cycles. A below-cut score alone cannot exclude a dip.",
        "keyline",
      ),
    );
    const alt = d.alternatives;
    if (alt.length) {
      out.append(node("h2", "Competing clocks"));
      const controls = block(out);
      const a = field(
        controls,
        "clockA",
        "Inspect",
        String(focus.a),
        choices(d),
      );
      const b = field(
        controls,
        "clockB",
        "Pin rival",
        String(focus.b),
        choices(d),
      );
      const redraw = () => {
        a.value = focus.a;
        b.value = focus.b;
      };
      a.onchange = () => {
        setClock(+a.value);
        redraw();
      };
      b.onchange = () => {
        if (+b.value === focus.a) setClock(focus.b);
        else {
          focus.b = +b.value;
          render.fold();
        }
        redraw();
      };
      if (alt.length < 2) b.parentElement.hidden = true;
      out.append(
        group(
          button("Compare cycles →", () => route("fold"), "bright"),
          submit(
            "Mask chosen dips and search again",
            () => run("periodic", { link: { run: record.id, index: focus.a } }),
            "maskSearch",
          ),
        ),
      );
      const ranked = more(out, "Scores, harmonics and search bounds");
      ranked.open = true;
      table(
        ranked,
        "Candidate clocks",
        ["Fit", "Period · d", "Hours", "Score", "In range", "Observed cycles"],
        alt.map((c) => [
          c.kind,
          fmt(c.period, 8),
          fmt(c.hours),
          fmt(c.score, 2),
          c.period < d.limits.periods[0] || c.period > d.limits.periods[1]
            ? "Outside"
            : "Inside",
          c.events.filter((e) => e.indices.length).length +
            " / " +
            c.events.length,
        ]),
      );
      ranked.append(
        node(
          "p",
          d.family.status +
            " · Harmonics are refitted, including outside the grid. Masking creates a new run using the chosen in-box cadences.",
        ),
      );
    } else
      out.append(
        node(
          "p",
          "No supported periodic peak. Inspect individual events and sampled intervals.",
        ),
        button("Inspect individual events", () => route("sparse")),
      );
    out.append(
      caution(),
      button("Check this search against noise", () =>
        s.state.inspectAlarm(record, d.alternatives[focus.a]?.clock),
      ),
    );
    report(out, record);
  };
  fold.append(
    node(
      "p",
      "Compare the same visits in orbital phase and elapsed time. A blank epoch cannot reject a recurrence.",
    ),
  );
  render.fold = () => {
    const out = outputs.fold,
      record = records.periodic;
    out.replaceChildren();
    if (!record?.result.alternatives.length) {
      out.append(
        node(
          "p",
          "First select a periodic fit, or inspect sparse events without choosing a period.",
        ),
        group(
          button("Period search", () => route("search"), "bright"),
          button("Sparse events", () => route("sparse")),
        ),
      );
      return;
    }
    const d = record.result,
      alts = d.alternatives;
    const opts = block(out);
    const a = field(
      opts,
      "primaryClock",
      "Inspect",
      String(focus.a),
      choices(d),
    );
    const b = field(opts, "rivalClock", "Rival", String(focus.b), choices(d));
    const change = (i, j, where) => {
      focus.a = i;
      focus.b = j;
      if ($("clockA")) {
        $("clockA").value = i;
        $("clockB").value = j;
      }
      render.fold();
      render.sync();
      $(where).focus({ preventScroll: true });
    };
    a.onchange = () =>
      change(+a.value, +a.value === focus.b ? focus.a : focus.b, a.id);
    b.onchange = () =>
      change(+b.value === focus.a ? focus.b : focus.a, +b.value, b.id);
    if (alts.length < 2) b.parentElement.hidden = true;
    else
      out.append(
        button("Swap clocks", () => change(focus.b, focus.a, "primaryClock")),
      );
    const zoom = field(
      opts,
      "foldScale",
      "Time scale",
      focus.zoom ? "transit" : "orbit",
      [
        ["orbit", "Full orbit · phase"],
        ["transit", "Crossing · trial durations"],
      ],
    );
    zoom.onchange = () => {
      focus.zoom = zoom.value === "transit";
      render.fold();
      $("foldScale").focus({ preventScroll: true });
    };
    compareClocks(s, out, d);
    out.append(
      group(
        button("Measure this clock →", () => route("measure"), "bright"),
        button("Test explanations", () => route("discrimination")),
        button("Sparse events", () => route("sparse")),
        button("Period search", () => route("search")),
      ),
    );
    report(out, record);
  };
  sparse.append(
    group(
      submit("Find isolated events", () => run("sparse"), "scanSparse", true),
      button("Period search", () => route("search")),
    ),
  );
  const model = more(sparse, "Experimental sequence comparison");
  model.append(warning());
  const artifact = file(
    model,
    "sequenceModel",
    "Local event model · trusted JSON",
    ".json",
  );
  model.append(
    submit(
      "Compare and refit",
      async () => run("events", { model: await read(artifact.files[0]) }),
      "scanSequence",
    ),
  );
  render.events = (record) => {
    const out = outputs.sparse;
    out.replaceChildren(node("h2", "Independent proposals"), warning());
    table(
      out,
      "Search arms",
      ["Method", "Windows evaluated", "Proposals", "List truncated"],
      Object.entries(record.result.methods).map(([k, m]) => [
        k,
        m.evaluated,
        m.events.length,
        m.truncated ? "Yes" : "No",
      ]),
    );
    out.append(
      node(
        "p",
        "Use the full report to compare physical refits, withheld estimates and the two score scales.",
      ),
    );
    report(out, record);
  };
  render.sparse = (record) => isolatedEvents(s, record);
}

// Both clocks reference the same row array, even where a residual fit masked rows.
function compareClocks(s, out, d) {
  const {
    draw,
    block,
    focus,
    field,
    key,
    ledger,
    track,
    visits,
    nearest,
    span,
    scale,
    fmt,
    pct,
    table,
    more,
  } = s;
  const primary = d.alternatives[focus.a],
    rival = d.alternatives[focus.b];
  const clocks = rival ? [primary, rival] : [primary];
  const plate = block(out, "instrument");
  const chart = draw(
    plate,
    "Aligned orbital folds with shared flux scale. Lower lanes show predicted epochs on true time.",
    rival ? 477 : 288,
  );
  const { box, dot, line, text } = chart;
  const tx = visits(chart, d, rival ? 362 : 204);
  const binsOf = (c) => (focus.zoom ? c.fold.transit : c.fold.orbit);
  const lanes = [],
    bins = clocks.flatMap(binsOf).filter((b) => b.indices.length);
  const range = span(bins.map((b) => b.mean_ppm));
  const pos = (c, phase) =>
    focus.zoom ? phase * ((24 * c.period) / c.hours) : phase;
  const bound = focus.zoom ? 1.5 : 0.5,
    x = scale([-bound, bound], 64, 795);
  for (const [i, c] of clocks.entries()) {
    const y0 = 33 + i * 154,
      y = scale(range, y0 + 98, y0 + 18);
    const ty = (rival ? 391 : 232) + i * 36;
    text(64, y0 - 9, (i ? "B" : "A") + "   " + fmt(c.period, 7) + " d");
    text(
      795,
      y0 - 9,
      "Phase 0 at " + fmt(Number(c.clock[0]), 6) + " JD",
      "end",
    );
    line(64, y0 + 107, 795, y0 + 107);
    line(x(0), y0, x(0), y0 + 106, "contactMark");
    for (const v of [-bound, 0, bound])
      text(
        x(v),
        y0 + 126,
        String(v),
        v === 0 ? "middle" : v < 0 ? "start" : "end",
      );
    for (const v of range) text(55, y(v) + 4, fmt(v, 0), "end");
    const filled = binsOf(c).filter((b) => b.indices.length);
    for (const b of filled) {
      const q = pos(c, (b.left + b.right) / 2),
        err = b.error_ppm;
      line(
        x(q),
        Math.max(y0, y(b.mean_ppm + err)),
        x(q),
        Math.min(y0 + 105, y(b.mean_ppm - err)),
        "whisker",
      );
      dot(x(q), y(b.mean_ppm), 3.2, i ? "rivalDot" : "datum");
    }
    text(32, ty + 5, i ? "B" : "A");
    line(64, ty, 795, ty);
    for (const e of c.events) {
      const w = Math.max(8, tx(e.stop) - tx(e.start));
      box(
        tx(e.center) - w / 2,
        ty - 9,
        w,
        18,
        e.indices.length ? (i ? "rivalBar" : "epoch") : "emptyEpoch",
      );
    }
    lanes.push({
      c,
      y,
      y0,
      ty,
      filled,
      ring: dot(0, 0, 7, "anchor"),
      phase: line(0, y0 + 2, 0, y0 + 107, "hairline"),
    });
  }
  const top = rival ? 362 : 204;
  text(64, top - 15, "Observed integrations · elapsed days");
  text(64, top + 98, "0");
  text(795, top + 98, fmt(d.span, 5) + " d", "end");
  const timeRule = line(0, top - 5, 0, top + 78, "hairline");
  plate.append(
    node(
      "p",
      "Folded means · ppm by " +
        (focus.zoom ? "trial duration from centre" : "phase") +
        ", with formal errors clipped at the plot edge. Bars mark predicted windows. Hollow bars have no exposures. Select a bin or a predicted window.",
      "keyline",
    ),
  );
  const slots = block(plate);
  const cycle = field(
    slots,
    "epochChoice",
    "Expected cycle · A",
    "",
    primary.events.map((e, i) => [
      String(i),
      e.cycle +
        " · " +
        (e.indices.length ? e.indices.length + " integrations" : "Gap"),
    ]),
  );
  const bin = field(
    slots,
    "foldBin",
    "Phase bin · A",
    "",
    binsOf(primary).map((b, i) => [
      String(i),
      fmt(b.left, 4) + " to " + fmt(b.right, 4) + " · " + b.indices.length,
    ]),
  );
  for (const [el, text] of [
    [cycle, "Select a cycle"],
    [bin, "Select a phase bin"],
  ]) {
    const hint = node("option", text);
    hint.value = "";
    hint.disabled = true;
    el.prepend(hint);
  }
  const status = block(plate, "readout");
  const detail = ledger(plate, d);
  let members = [];
  const slide = track(plate, "Contributing exposure", 1, "foldMember", 0, (i) =>
    select(members[i]),
  );
  const rowStatus = node("p", null, "keyline");
  plate.append(rowStatus);
  function position(mark, x, y) {
    mark.setAttribute("visibility", x == null ? "hidden" : "visible");
    if (x != null) {
      mark.setAttribute("cx", x);
      mark.setAttribute("cy", y);
    }
  }
  function rule(mark, x) {
    mark.setAttribute("visibility", x == null ? "hidden" : "visible");
    if (x != null) {
      mark.setAttribute("x1", x);
      mark.setAttribute("x2", x);
    }
  }
  function select(index) {
    const r = d.rows[index];
    slide.disabled = members.length < 2;
    slide.max = Math.max(0, members.length - 1);
    slide.value = Math.max(0, members.indexOf(index));
    slide.setAttribute(
      "aria-valuetext",
      r ? "Cadence " + r.cadence : "No contributor",
    );
    const phases = [];
    for (const lane of lanes) {
      const c = lane.c,
        b = lane.filled.find((b) => b.indices.includes(index));
      position(
        lane.ring,
        b ? x(pos(c, (b.left + b.right) / 2)) : null,
        b ? lane.y(b.mean_ppm) : null,
      );
      const coord = r ? pos(c, c.fold.phase[index]) : null;
      const visible = coord != null && Math.abs(coord) <= bound;
      rule(lane.phase, visible ? x(coord) : null);
      phases.push(
        !r
          ? ""
          : b
            ? "cycle " +
              c.fold.cycle[index] +
              " · phase " +
              fmt(c.fold.phase[index], 6)
            : visible
              ? "masked in this fit"
              : "outside this crossing",
      );
    }
    rowStatus.textContent = r ? phases.join("   /   ") : "";
    rule(timeRule, r ? tx(r.day) : null);
    if (r) {
      focus.key = key(d, r);
      focus.foldKey = focus.key;
      focus.gap = null;
    }
    detail(
      r,
      r
        ? "Row " + (members.indexOf(index) + 1) + " of " + members.length
        : "No contribution. No absence can be inferred.",
    );
  }
  function pickBin(i, ref) {
    bin.value = i;
    cycle.selectedIndex = 0;
    const b = binsOf(primary)[i];
    members = b.indices;
    status.textContent = members.length
      ? fmt(b.mean_ppm, 2) +
        " ± " +
        fmt(b.error_ppm, 2) +
        " ppm · " +
        b.cycles +
        " cycles · largest weight " +
        pct(b.dominant_fraction)
      : "Unsampled phase interval";
    select(members.includes(ref) ? ref : members[0]);
  }
  function pickEvent(i) {
    cycle.value = i;
    bin.selectedIndex = 0;
    const e = primary.events[i];
    members = e.indices;
    status.textContent =
      e.jd +
      " JD TDB · " +
      pct(e.fraction) +
      " coverage · " +
      (e.loss_ppm == null
        ? "No measured loss"
        : fmt(e.loss_ppm, 2) + " ppm box loss");
    select(members[0]);
    if (!members.length) {
      focus.gap = {
        run: s.records.periodic.id,
        index: focus.a,
        cycle: e.cycle,
      };
      rule(timeRule, tx(e.center));
    }
  }
  bin.onchange = () => pickBin(+bin.value);
  cycle.onchange = () => pickEvent(+cycle.value);
  chart.pick((u, v) => {
    const lane = nearest(lanes, (l) =>
      Math.min(Math.abs(v - l.ty), Math.abs(v - l.y0 - 54)),
    );
    const c = lane.c;
    if (v > top - 4 && c.events.length) {
      const event = nearest(c.events, (e) => Math.abs(tx(e.center) - u));
      if (c === primary) return pickEvent(c.events.indexOf(event));
      members = event.indices;
      cycle.selectedIndex = bin.selectedIndex = 0;
      status.textContent =
        "B · " + event.jd + " JD TDB · " + pct(event.fraction) + " coverage";
      select(members[0]);
      if (!members.length) rule(timeRule, tx(event.center));
      return;
    }
    const b = nearest(binsOf(c), (b) =>
      Math.abs(x(pos(c, (b.left + b.right) / 2)) - u),
    );
    if (c === primary) return pickBin(binsOf(c).indexOf(b));
    members = b.indices;
    cycle.selectedIndex = bin.selectedIndex = 0;
    status.textContent =
      "B · " +
      members.length +
      " contributors · " +
      fmt(b.mean_ppm, 2) +
      " ppm";
    select(members[0]);
  });
  const known = d.rows.findIndex((r) => key(d, r) === focus.key);
  const slot = binsOf(primary).findIndex((b) => b.indices.includes(known));
  const gap = focus.gap;
  const empty =
    gap?.run === s.records.periodic.id && gap.index === focus.a
      ? primary.events.findIndex((e) => e.cycle === gap.cycle)
      : -1;
  if (empty >= 0) pickEvent(empty);
  else if (slot >= 0) pickBin(slot, known);
  else if (known >= 0) {
    members = [known];
    cycle.selectedIndex = bin.selectedIndex = 0;
    status.textContent = "Retained exposure";
    select(known);
  } else if (lanes[0].filled.length)
    pickBin(
      binsOf(primary).indexOf(
        nearest(lanes[0].filled, (b) => Math.abs(b.left + b.right)),
      ),
    );
  else pickBin(binsOf(primary).length / 2);
  const notes = more(out, "Coverage by predicted cycle");
  notes.open = true;
  table(
    notes,
    "Expected crossings",
    ["Clock", "Cycle", "Centre · JD TDB", "Coverage", "Rows", "Box loss · ppm"],
    clocks.flatMap((c, i) =>
      c.events.map((e) => [
        i ? "B" : "A",
        e.cycle,
        e.jd,
        e.indices.length ? pct(e.fraction) : "Gap",
        e.indices.length,
        fmt(e.loss_ppm, 2),
      ]),
    ),
  );
}
function isolatedEvents(s, record) {
  const {
    outputs,
    draw,
    visits,
    block,
    field,
    profile,
    focus,
    fmt,
    more,
    table,
    warning,
    report,
    submit,
    run,
    group,
    route,
  } = s;
  const d = record.result,
    out = outputs.sparse;
  out.replaceChildren(
    node("h2", "Observed windows"),
    node("p", d.status + " · " + d.valid_trials + " supported trials"),
  );
  const art = draw(
    out,
    "Recorded intervals and candidate windows in elapsed days",
    115,
  );
  const x = visits(art, d, 54);
  art.text(64, 24, "Observations");
  art.text(795, 24, "Days from " + d.origin + " JD TDB", "end");
  for (const e of d.events) {
    art.box(
      x(e.center - e.width / 2),
      42,
      Math.max(4, x(e.width) - x(0)),
      24,
      e.partial ? "emptyEpoch" : "epoch",
    );
  }
  art.text(64, 95, "0");
  art.text(795, 95, fmt(d.span, 4), "end");
  if (d.events.length) {
    const list = d.events.map((e) => [
      String(e.id),
      "#" + e.id + " · " + e.jd + " · " + e.status,
    ]);
    const pick = field(out, "singleEvent", "Local event", list[0][0], list);
    const panel = block(out, "");
    function show() {
      const e = d.events[+pick.value - 1];
      panel.replaceChildren(node("h3", e.status));
      const ids = d.rows.flatMap((r, i) =>
        Math.abs(r.day - e.center) <= e.width * 1.8 ? [i] : [],
      );
      profile(
        panel,
        d,
        ids,
        e.center,
        e.width * 24,
        null,
        focus,
        "isolatedRow",
      );
      panel.append(
        node(
          "p",
          "Usable samples before / inside / after · " +
            [e.left, e.inside, e.right].join(" / ") +
            ". Trial width " +
            fmt(e.width * 24) +
            " h. " +
            (e.partial ? "Truncated window. " : "") +
            "A single dip does not establish a period.",
        ),
      );
      if (e.alternative)
        panel.append(
          node(
            "p",
            "Competing shape · " +
              e.alternative.kind +
              " · Δχ² " +
              fmt(e.alternative.delta_chi2, 2),
          ),
        );
    }
    pick.onchange = show;
    show();
    art.pick((u) => {
      pick.value = s.nearest(d.events, (e) => Math.abs(x(e.center) - u)).id;
      show();
    });
    const anchors = d.aliases.anchors;
    if (list.length > 1) {
      const pair = block(out);
      const a = field(
          pair,
          "firstAnchor",
          "First event",
          anchors[0] || 1,
          list,
        ),
        b = field(
          pair,
          "lastAnchor",
          "Second event",
          anchors[1] || list.length,
          list,
        );
      out.append(
        submit(
          "Test this pair",
          () => run("sparse", { pair: [+a.value, +b.value] }),
          "pairSparse",
        ),
      );
    }
  }
  out.append(node("h2", "Possible recurrences"), node("p", d.aliases.status));
  for (const m of d.aliases.modes) {
    const lane = more(
      out,
      m.cycles + " cycles · " + fmt(m.period_days, 7) + " d · " + m.status,
    );
    lane.append(
      node(
        "p",
        "Conditional interval " +
          m.interval_days.map((v) => fmt(v, 7)).join(" – ") +
          " d",
      ),
    );
    if (m.past.length)
      table(
        lane,
        "Predicted intervening windows",
        ["Cycle", "JD TDB", "Evidence"],
        m.past.map((r) => [r.cycle, r.jd, r.status]),
      );
    else lane.append(node("p", "No intervening window to test."));
  }
  out.append(
    warning(),
    group(button("Review contact support", () => route("measure"))),
  );
  report(out, record);
}
