"use strict";
const $ = (id) => document.getElementById(id),
  data = JSON.parse($("data").textContent),
  plan = data.plan,
  binary = !!data.tests,
  small = matchMedia("(max-width:600px)"),
  positions = new Map(),
  signals = data.planets || [],
  fits = data.comparison?.fits || [],
  tabs = binary
    ? ["Passages", "Grid", "Eclipses"]
    : ["Timing", "Changes", "Interactions", "Measurements"],
  clocks = ["Clean", "Adjusted", "Original"],
  tests = ["Moving", "Stationary", "Unmasked"];
let tab = tabs[0],
  focusSignal = 0,
  signal = 0,
  clock = 0,
  metric = 0,
  family = 0,
  model = 0,
  controlled = true;
const chosen = new Map(),
  cycles = new Map();
/* @SERIES@ */
function menu(id, name, items, i, set) {
  const select = $(id);
  $(id === "mode" ? "assumptions" : "selection").hidden = !items.length;
  $(id + "Name").textContent = name;
  select.replaceChildren(...items.map((s, j) => new Option(s, j)));
  select.selectedIndex = i;
  select.onchange = () => {
    set(select.selectedIndex);
    render();
  };
}
function headline(label, value) {
  $("lead").textContent = label;
  $("verdict").textContent = value;
}
function domain(xs) {
  const lo = Math.min(...xs),
    hi = Math.max(...xs),
    margin = Math.max(0.01, (hi - lo) * 0.02);
  return [lo - margin, hi + margin];
}
function trace(root, options) {
  const pts = options.points;
  if (!pts.length) {
    root.append(p("No samples here.", "warn"));
    return;
  }
  plot(root, { lines: [], domain: domain(pts.map((d) => d.x)), ...options });
  for (const tick of root.querySelectorAll(".plot text")) {
    if (Number(tick.textContent) === 0) tick.textContent = "0";
  }
  const marks = root.querySelectorAll(".plot circle");
  let j = 0;
  for (const d of pts) {
    if (d.y == null) continue;
    const m = marks[j++];
    if (d.late) m.classList.add("late");
    if (d.mask) m.classList.add("masked");
    if (d.other) {
      const x = m.getAttribute("cx"),
        y = m.getAttribute("cy");
      const node = mark(m.parentNode, "rect", {
        x: x - 3.5,
        y: y - 3.5,
        width: 7,
        height: 7,
        fill: "var(--accent)",
        transform: "rotate(45 " + x + " " + y + ")",
      });
      if (d.late) {
        node.setAttribute("stroke", "var(--accent)");
        node.setAttribute("fill", "var(--base)");
        node.setAttribute("stroke-width", 2);
      }
      m.before(node);
      m.remove();
    }
  }
}
function rowTitle(r) {
  return "Cycle " + r.cycle + " · " + r.source;
}
function detail(pick, r) {
  const rows = [
    ["Event", rowTitle(r)],
    ["Setting", r.setting],
    ["Clock correction", fmt(r.correction_min, 3) + " min"],
    ["Host light", pct(r.share)],
  ];
  if (!r.reason)
    rows.push(
      ["BJD TDB", r.bjd_tdb],
      ["Time error", fmt(r.error_min, 4) + " min"],
      ["Duration", r.duration ? pm(...r.duration) + " min" : "—"],
      ["Measured depth", r.depth ? pm(...r.depth, 1) + " ppm" : "—"],
    );
  pick.replaceChildren(list(rows));
  if (r.reason || r.flagged)
    pick.prepend(p(r.reason || "Flagged for activity or poor fit", "warn"));
}
function track(a, points, note, lines = [], axis = null) {
  const pick = el("div"),
    i = points.findIndex(
      (d) =>
        d.s === (tab === "Timing" ? focusSignal : signal) &&
        d.r.cycle === cycles.get(d.s),
    );
  positions.delete("track");
  trace(a, {
    points,
    lines,
    key: "track",
    note,
    domain: axis || domain(points.map((d) => d.x)),
    initial:
      i < 0
        ? Math.max(
            0,
            points.findIndex((d) => d.s === signal),
          )
        : i,
    read: (d) => signals[d.s].name + " · " + rowTitle(d.r) + " · " + d.label,
    onPick: (j) => {
      const d = points[j];
      focusSignal = d.s;
      cycles.set(d.s, d.r.cycle);
      detail(pick, d.r);
    },
  });
  a.append(pick);
}
function timing(planet) {
  const mode = clocks[clock],
    c = planet.clocks[mode],
    [a, b] = split("Observed minus calculated", "Clock sensitivity");
  headline(
    planet.name + " · later RMS",
    c.test_rms != null ? fmt(c.test_rms) + " min" : "Unavailable",
  );
  const peer = signals.length === 2 ? 1 - signal : null;
  const points = [];
  for (const s of peer == null ? [signal] : [signal, peer]) {
    const other = signals[s];
    for (const q of other.clocks[mode].points) {
      const r = other.rows.find((z) => z.cycle === q.cycle);
      points.push({
        s,
        r,
        x: Number(q.time) - Number(signals[0].epoch),
        y: q.residual_min,
        err: q.error_min,
        other: s !== signal,
        late: !q.early,
        label:
          pm(q.residual_min, q.error_min, 3) +
          " min · " +
          (q.early ? "earlier" : "later") +
          (r.flagged ? " · flagged" : ""),
      });
    }
  }
  if (c.reason) a.append(p(planet.name + " · " + c.reason, "warn"));
  points.sort((x, y) => x.x - y.x);
  if (points.length)
    track(
      a,
      points,
      "Minutes by day from " +
        signals[0].epoch +
        ". Circles show " +
        planet.name +
        (peer == null ? "" : ", diamonds show " + signals[peer].name) +
        ". Open marks were held out. Bars show measurement and clock uncertainty.",
    );
  for (const [i, k] of clocks.entries()) {
    const f = planet.clocks[k];
    choice(
      b,
      "clock" + i,
      i === clock,
      k,
      f.points.length + " times",
      [
        "Corrections applied, flagged events excluded",
        "Corrections applied, flagged events kept",
        "Recorded times, flagged events kept",
      ][i] +
        (f.reason
          ? ""
          : " · earlier χ² " +
            fmt(f.training_chi2, 1) +
            " / " +
            f.training_dof +
            " dof"),
      () => (clock = i),
    );
  }
  if (!c.reason)
    b.append(
      h("Earlier fit"),
      list([
        ["Epoch", c.epoch],
        ["Period", fmt(c.period_days, 9) + " d"],
        ["Later χ²", fmt(c.test_chi2)],
        ["Later times", c.test_count],
      ]),
    );
  for (const pair of data.pairs[mode].filter((v) =>
    [v.first, v.second].includes(planet.name),
  )) {
    b.append(
      h(pair.first + " × " + pair.second),
      p(
        pair.pairs.length +
          " nearby pairs · r " +
          fmt(pair.correlation, 3) +
          " · descriptive only",
      ),
    );
  }
  links(b, "Interactions", "Measurements");
}
const metrics = ["duration", "depth"];
function changes(planet) {
  const key = metrics[metric],
    unit = metric ? "ppm" : "min",
    m = planet.changes[key],
    fit = controlled ? m.clean : m.raw;
  const [a, b] = split(
    metric ? "Transit depth" : "First to last contact",
    "Trend checks",
  );
  headline(
    planet.name + " · per year",
    fit.reason ? "Withheld" : pm(fit.slope, fit.error) + " " + unit,
  );
  const points = [];
  for (const r of planet.rows) {
    const v = r[controlled && metric ? "intrinsic" : key];
    if (r.reason || !v || (controlled && r.flagged)) continue;
    points.push({
      r,
      s: signal,
      x: Number(r.expected) - Number(planet.epoch),
      y: v[0],
      err: v[1],
      label: pm(...v) + " " + unit + " · " + r.setting,
    });
  }
  if (points.length) {
    const level = points.map((d) => d.y).sort((a, b) => a - b)[
      Math.floor(points.length / 2)
    ];
    const lines = [];
    if (!fit.reason)
      for (const group of controlled ? fit.settings : [null]) {
        const a = points.filter((d) => !group || group === d.r.setting);
        if (a.length > 1)
          lines.push(a.map((d) => [d.x, fit.fitted[d.r.source] - level]));
      }
    points.forEach((d) => (d.y -= level));
    track(
      a,
      points,
      "Change from the median of " +
        fmt(level) +
        " " +
        unit +
        " by day from cycle zero. Lines show the fitted trend within each baseline. All dates contribute.",
      lines,
    );
  } else a.append(p("This series has no usable " + key + " readings.", "warn"));
  for (const [i, s] of [m.clean, m.raw].entries()) {
    choice(
      b,
      "trend" + i,
      controlled === (i === 0),
      i ? "As measured" : "Controlled",
      s.reason ? "Withheld" : pm(s.slope, s.error) + " " + unit + "/yr",
      i
        ? "All usable events with a common baseline"
        : "Separate settings, no flagged events" +
            (metric ? ", host light corrected" : ""),
      () => (controlled = !i),
    );
  }
  if (fit.reason) b.append(p(fit.reason, "warn"));
  else
    b.append(
      h("Remove one event"),
      p(
        fit.omitted
          ? fit.omitted.map((x) => fmt(x, 3)).join(" to ") + " " + unit + "/yr"
          : "At least one omission loses a setting.",
        "spotlight",
      ),
      p(
        fit.persistent
          ? "Direction survives omission and the full slope exceeds three standard errors."
          : "The trend fails the strength or omission check.",
      ),
      list([
        ["Measurements", fit.count],
        ["Span", fmt(fit.span_years) + " yr"],
        ["χ²", fmt(fit.chi2)],
      ]),
    );
  b.append(
    p(
      "Exposure averaging applies to fitted windows. Check integration changes and shared noise before interpreting drift.",
    ),
  );
  links(b, "Measurements", "Timing");
}
function interactions(planet) {
  const [a, b] = split("Later predictions", "Earlier fit order"),
    f = fits[family];
  if (!f) {
    headline("Interactions", "Withheld");
    a.append(
      p(data.comparison?.reason || "No two-planet families supplied.", "warn"),
    );
    links(b, "Timing");
    return;
  }
  headline("Combined later χ²", fmt(f.test));
  const c = f.clocks[signal],
    base = planet.clocks.Clean;
  const points = c.points.map((q, i) => {
    const r = planet.rows.find((v) => v.cycle === q.cycle);
    const prediction = q.prediction_min - base.points[i].prediction_min;
    return {
      r,
      s: signal,
      x: q.cycle,
      y: base.points[i].residual_min,
      err: q.error_min,
      late: !q.early,
      prediction,
      label:
        "observed " +
        fmt(base.points[i].residual_min, 3) +
        " · model " +
        fmt(prediction, 3) +
        " · residual " +
        fmt(q.residual_min, 3) +
        " min",
    };
  });
  const segments = [];
  for (const d of points) {
    if (segments.at(-1)?.at(-1)[0] !== d.x - 1) segments.push([]);
    segments.at(-1).push([d.x, d.prediction]);
  }
  track(
    a,
    points,
    planet.name +
      " · minutes from the clean linear clock by cycle. Line shows " +
      f.name +
      ". Open points test the forecast. Bars show timing errors.",
    segments,
  );
  if (f.elements) {
    a.append(
      h("Initial orbits"),
      list(
        f.elements.map((e, i) => [
          signals[i].name,
          e.mass_earth + " M⊕ · e " + e.e + " · ω " + e.omega_deg + "°",
        ]),
      ),
      p(
        "Step difference " +
          fmt(f.step_min * 60, 3) +
          " s · closest sampled separation " +
          fmt(f.hill_distance, 2) +
          " mutual Hill radii.",
      ),
    );
  }
  b.append(
    p(
      "Two clocks fitted only through " +
        plan.train_through +
        ". Later χ² includes their forecast covariance. Lower is better.",
    ),
  );
  for (const [i, r] of fits.entries()) {
    choice(
      b,
      "family" + i,
      i === family,
      r.name,
      "Δχ² " + fmt(r.delta),
      "Earlier " + fmt(r.train) + " · later " + fmt(r.test),
      () => (family = i),
    );
  }
  b.append(
    h("Remaining alternatives"),
    p(data.comparison.near.join(" · "), "spotlight"),
    p(
      "Within 9 χ² of the best fit to earlier events. This finite grid cannot determine unique masses or eccentricities.",
    ),
  );
  flags(
    b,
    data.comparison.rejected.map((r) => r.name + " · " + r.reason),
  );
  if (data.comparison.reason) b.append(p(data.comparison.reason, "warn"));
  links(b, "Timing");
}
function measurements(planet) {
  const i = Math.max(
      0,
      planet.rows.findIndex((r) => r.cycle === cycles.get(signal)),
    ),
    r = planet.rows[i],
    t = r.table;
  menu("mode", "Event", planet.rows.map(rowTitle), i, (j) =>
    cycles.set(signal, planet.rows[j].cycle),
  );
  const [a, b] = split(t ? "Measured flux" : "Measured centre", "Observation");
  headline(
    "Usable events",
    planet.rows.filter((v) => !v.reason).length + " / " + planet.rows.length,
  );
  const details = el("div");
  detail(details, r);
  b.append(details);
  if (t) {
    const points = t.times.map((x, j) => ({ x, y: t.ppm[j] }));
    const lines = [];
    if (r.model_ppm)
      for (const [j, d] of points.entries()) {
        if (
          !j ||
          d.x - points[j - 1].x >
            (1.8 *
              plan.planets[signal].events.find((v) => v.cycle === r.cycle)
                .window.exposure_s) /
              60
        )
          lines.push([]);
        lines.at(-1).push([d.x, r.model_ppm[j]]);
      }
    trace(a, {
      key: "window" + r.source,
      points,
      lines,
      note: "Flux in ppm by minute from nominal transit. Line shows the integrated fit where available.",
      read: (d, k) =>
        "Cadence " +
        t.cadences[k] +
        " · " +
        fmt(d.x, 3) +
        " min · " +
        fmt(d.y, 1) +
        " ppm",
    });
    a.append(
      p(
        t.observation +
          " · " +
          t.excluded +
          " excluded in window · " +
          t.untimed +
          " untimed in table",
      ),
      p("Table SHA-256 · " + t.table_sha256, "small"),
    );
    if (r.peak != null)
      b.append(
        p(
          "Positive structure " +
            fmt(r.peak) +
            " σ · reduced χ² " +
            fmt(r.reduced_chi2),
        ),
      );
  } else
    a.append(
      el("div", r.bjd_tdb, "reading"),
      p("Supplied BJD TDB centre. No exposure profile supplied."),
    );
  const flagged = planet.rows.filter((v) => v.reason || v.flagged);
  if (flagged.length) b.append(h("Outside the clean fit"));
  for (const v of flagged)
    choice(
      b,
      "flag" + v.cycle,
      r === v,
      "Cycle " + v.cycle,
      v.reason || "Flagged",
      v.source,
      () => cycles.set(signal, v.cycle),
    );
  links(a, "Timing", "Changes");
}
function binaryStudy() {
  const name = tests[model],
    all = data.tests[name],
    best = all.grid[0],
    events = best.events;
  const index = Math.max(
      0,
      events.findIndex((d) => d.cycle === chosen.get(name)),
    ),
    d = events[index];
  menu("mode", "Trial", tests, model, (i) => (model = i));
  menu(
    "select",
    "Orbit",
    tab === "Passages" ? events.map((o) => "Orbit " + o.cycle) : [],
    index,
    (i) => chosen.set(name, events[i].cycle),
  );
  headline(
    name === "Unmasked" ? "Unsafe comparison" : name + " · grid search",
    name === "Unmasked"
      ? "Control only"
      : best.match
        ? "Candidate"
        : best.supported < 3
          ? "Limited support"
          : "No match",
  );
  const [a, b] = split(
    tab === "Passages"
      ? "Across the binary"
      : tab === "Grid"
        ? "Period and phase"
        : "Eclipse control",
    tab === "Passages" ? "Orbit support" : "Compare trials",
  );
  if (name === "Unmasked")
    a.append(
      p(
        "Stellar eclipses count as signal here. Never use this control to select a candidate.",
        "warn",
      ),
    );
  if (tab === "Passages" && d) {
    const unsafe = name === "Unmasked";
    const pts = d.hours.map((x, i) => ({
      x,
      y: d.eclipse[i] && !unsafe ? null : d.loss_ppm[i],
      mask: d.eclipse[i],
    }));
    const lines = [];
    for (const [i, v] of pts.entries()) {
      if (!i || v.x - pts[i - 1].x > (2 * plan.exposure_s) / 3600)
        lines.push([]);
      lines.at(-1).push([v.x, d.model_ppm[i]]);
    }
    a.append(
      p(
        fmt(best.period, 4) +
          " d · conjunction offset " +
          fmt(best.offset, 4) +
          " d · orbit " +
          d.cycle,
        "mini",
      ),
    );
    trace(a, {
      points: pts,
      key: name + d.cycle,
      initial: pts.reduce(
        (j, v, i) =>
          v.y != null && (pts[j].y == null || d.model_ppm[i] > d.model_ppm[j])
            ? i
            : j,
        0,
      ),
      lines,
      flip: true,
      note:
        "Light loss in ppm by hour from barycentric conjunction. Line shows the original disk template. " +
        (unsafe
          ? "Dim points fall in stellar eclipses."
          : "Gaps include masked eclipses. Scrub for exact values."),
      read: (v, i) =>
        fmt(v.x, 3) +
        " h · " +
        fmt(d.loss_ppm[i], 1) +
        " ppm" +
        (d.eclipse[i] ? " · eclipse" : "") +
        " · primary " +
        fmt(d.hosts[0][i], 1) +
        (d.hosts.length > 1 ? " · secondary " + fmt(d.hosts[1][i], 1) : "") +
        " ppm · cadence " +
        d.cadences[i],
    });
    a.append(h("Predicted loss by star"));
    for (const [j, values] of d.hosts.entries()) {
      const peak = Math.max(...values),
        times = d.hours.filter((x, k) => values[k] > 0);
      a.append(
        p(
          (j ? "Secondary" : "Primary") +
            " · " +
            (times.length
              ? fmt(peak, 1) +
                " ppm peak · " +
                fmt(times[0]) +
                " to " +
                fmt(times.at(-1)) +
                " h"
              : "No sampled crossing"),
        ),
      );
    }
    b.append(
      p(
        best.passed +
          " of " +
          best.supported +
          " supported orbits reach 3 σ. Combined score " +
          fmt(best.score) +
          ".",
      ),
    );
    const rail = el("div", "", "passages");
    for (const v of events)
      choice(
        rail,
        "event" + events.indexOf(v),
        v === d,
        "Orbit " + v.cycle,
        v.z == null ? "Unsupported" : fmt(v.z) + " σ",
        v.hours.length + " exposures · " + v.masked + " in eclipse windows",
        () => chosen.set(name, v.cycle),
      );
    b.append(rail);
  } else if (tab === "Passages")
    a.append(p("No data near this trial conjunction.", "warn"));
  if (tab === "Grid") {
    const pts = all.grid
      .map((r, i) => ({ x: r.period, y: r.score, late: !r.match, r, i }))
      .sort((a, b) => a.x - b.x || a.r.offset - b.r.offset);
    const details = el("div");
    trace(a, {
      points: pts,
      key: "grid" + name,
      initial: pts.findIndex((v) => v.i === 0),
      note: "Matched score by period in days. Filled marks pass both checks. Unsupported trials have no mark.",
      read: (v) =>
        "Period " +
        v.x +
        " · offset " +
        v.r.offset +
        " d · score " +
        fmt(v.y) +
        " · " +
        v.r.passed +
        " orbits above threshold",
      onPick: (i) => {
        const r = pts[i].r;
        details.replaceChildren(
          list([
            ["Offset", r.offset + " d"],
            ["Template scale", fmt(r.scale, 3)],
            ["Supported orbits", r.supported],
            ["At least 3 σ", r.passed],
          ]),
        );
      },
    });
    a.append(
      details,
      p(
        "The passage view shows the leading trial in this grid. Passing trials rank first, then the highest score.",
      ),
    );
  }
  if (tab === "Eclipses") {
    a.append(
      p(data.table.masked + " masked exposures", "reading"),
      p(
        "Both conjunctions are excluded within " +
          fmt(data.table.half_width_min, 1) +
          " minutes, including half an exposure and " +
          plan.guard_min +
          " minutes of extra margin.",
      ),
    );
    a.append(
      list([
        ["Outside eclipses", data.table.used],
        ["Other exclusions", data.table.excluded],
        ["Binary period", plan.period_days + " d"],
        ["Primary light", pct(plan.primary_share)],
      ]),
      p(
        "Inspect residual eclipses and repeat with a wider margin. The stationary control holds the primary at the barycentre.",
      ),
    );
  }
  if (tab !== "Passages")
    for (const [i, v] of tests.entries()) {
      const r = data.tests[v],
        q = r.grid[0];
      choice(
        b,
        "test" + i,
        i === model,
        v,
        r.matches + " / " + r.grid.length + " pass",
        "Best " +
          q.period +
          " d · score " +
          fmt(q.score) +
          " · " +
          q.passed +
          " orbits",
        () => (model = i),
      );
    }
  b.append(
    p(
      "Requires a combined score of 7 and three distinct orbits at 3 σ each. Scores assume white noise and do not give a false alarm probability.",
      "warn",
    ),
  );
  links(b, ...tabs.filter((t) => tab !== t));
}
function render() {
  Array.from($("tabs").children).forEach((n, j) =>
    n.setAttribute("aria-pressed", tab === tabs[j]),
  );
  if (binary) return binaryStudy();
  menu(
    "select",
    "Signal",
    signals.map((v) => v.name),
    signal,
    (i) => (focusSignal = signal = i),
  );
  if (tab === "Timing")
    menu("mode", "Clock", clocks, clock, (i) => (clock = i));
  if (tab === "Changes")
    menu("mode", "Measure", ["Duration", "Depth"], metric, (i) => (metric = i));
  if (tab === "Interactions")
    menu(
      "mode",
      "Family",
      fits.map((v) => v.name),
      family,
      (i) => (family = i),
    );
  ({
    Timing: timing,
    Changes: changes,
    Interactions: interactions,
    Measurements: measurements,
  })[tab](signals[signal]);
}
document.title = plan.target + " · Transit changes";
$("title").textContent = plan.target;
$("stage").textContent =
  (binary ? "Moving hosts" : "Transit changes") +
  " · " +
  plan.kind +
  " · BJD TDB";
$("context").textContent = binary
  ? "Circular, edge-on test · " +
    plan.periods_days.length * plan.offsets_days.length +
    " trial orbits · experimental"
  : signals.length +
    " signal" +
    (signals.length === 1 ? "" : "s") +
    " · fit clock through " +
    plan.train_through +
    " · later events withheld";
for (const t of tabs) {
  const btn = el("button", t);
  btn.onclick = () => go(t);
  $("tabs").append(btn);
}
$("theme").onchange = () =>
  (document.documentElement.dataset.theme = $("theme").value);
$("reset").onclick = () => {
  tab = tabs[0];
  focusSignal = model = clock = signal = family = metric = 0;
  controlled = true;
  chosen.clear();
  cycles.clear();
  positions.clear();
  $("origin").open = false;
  render();
};
$("receipts").append(
  p("Study SHA-256 · " + data.input_sha256, "small"),
  p(
    "See result.json for inputs, exclusions, assumptions and full numerical results. Keep both files private.",
  ),
);
if (binary)
  $("receipts").append(
    p("Table SHA-256 · " + data.table.table_sha256, "small"),
  );
small.addEventListener("change", () => {
  const id = document.activeElement.id;
  render();
  if (id) $(id)?.focus({ preventScroll: true });
});
render();
