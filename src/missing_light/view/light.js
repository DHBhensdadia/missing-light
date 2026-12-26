"use strict";
const $ = (id) => document.getElementById(id),
  data = JSON.parse($("data").textContent),
  plan = data.plan,
  profiles = !!data.visits,
  small = matchMedia("(max-width:600px)"),
  positions = new Map(),
  models = new Map(),
  baselines = ["Linear", "Quadratic"],
  tabs = profiles
    ? ["Profiles", "Sensitivity", "Visits"]
    : ["Phase", "Eclipses", "Measurements"],
  pairs = data.eclipses?.pairs || [],
  metrics = ["depth", "duration", "offset"];
let tab = tabs[0],
  order = 0,
  visit = 0,
  cycle = 0,
  member = 0,
  measure = 0,
  term = 0,
  residual = false;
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
}
function toggle(a) {
  const btn = el("button", residual ? "Show flux" : "Show residuals");
  btn.id = "residual";
  btn.onclick = () => {
    residual = !residual;
    render();
    $("residual").focus({ preventScroll: true });
  };
  a.append(btn);
}
function samples(a, t, y, model, ids, key, exposure) {
  const lines = [];
  const points = t.map((x, i) => {
    if (model && !residual) {
      if (!i || x - t[i - 1] > 2.2 * exposure) lines.push([]);
      lines.at(-1).push([x, model[i]]);
    }
    return { x, y: residual && model ? y[i] - model[i] : y[i] };
  });
  trace(a, {
    points,
    key,
    lines,
    initial: Math.floor(t.length / 2),
    note:
      (residual && model ? "Measured minus model" : "Relative flux") +
      " in ppm by minute from the expected centre." +
      (model && !residual ? " Line shows the integrated fit." : ""),
    read: (v, i) =>
      "Cadence " +
      ids[i] +
      " · " +
      fmt(v.x, 3) +
      " min · flux " +
      fmt(y[i], 1) +
      (model
        ? " · model " +
          fmt(model[i], 1) +
          " · difference " +
          fmt(y[i] - model[i], 1)
        : "") +
      " ppm",
  });
  if (model && points.length) toggle(a);
}
function phaseView() {
  const f = data.fits[order],
    [a, b] = split("One orbit of light", "Component tests");
  headline("Stable across baselines", data.stable.length + " of 4");
  menu("mode", "Trend", baselines, order, (i) => (order = i));
  menu(
    "select",
    "Term",
    f.components.map((v) => v.name),
    term,
    (i) => (term = i),
  );
  if (f.reason) {
    headline("Phase fit", "Withheld");
    a.append(p(f.reason, "warn"));
    links(b, "Eclipses");
    return;
  }
  const q = f.components[term],
    drill = el("details"),
    caption = el("summary"),
    picker = el("select"),
    readout = el("p", "", "meta");
  picker.id = "cadence";
  picker.setAttribute("aria-label", "Exposure in phase bin");
  drill.id = "exposures";
  drill.append(caption, picker, readout);
  drill.open = positions.get("expanded") === true;
  drill.ontoggle = () => {
    if (drill.isConnected) positions.set("expanded", drill.open);
  };
  const parts = [
    "Cosine light can combine reflected and thermal radiation. One band cannot separate them.",
    "The sine term can include beaming and a displaced brightness maximum.",
    "Power at twice the orbital frequency can include stellar variability as well as tidal distortion.",
    "The fitted loss assumes the supplied phase, duration and contact shape of eclipse B.",
  ];
  trace(a, {
    key: "fold",
    onPick: (i) => {
      const ids = f.bins[i].indices;
      caption.textContent = "Inspect " + ids.length + " exposures";
      picker.replaceChildren(
        ...ids.map((j) => new Option("Cadence " + f.cadences[j], j)),
      );
      picker.selectedIndex = positions.get("fold-bin" + i) ?? 0;
      picker.onchange = () => {
        positions.set("fold-bin" + i, picker.selectedIndex);
        const j = Number(picker.value);
        readout.textContent =
          "Day " +
          fmt(f.days[j], 7) +
          " from epoch · phase " +
          fmt(f.phases[j], 6) +
          " · raw " +
          fmt(f.raw_ppm[j], 1) +
          " · corrected " +
          fmt(f.corrected_ppm[j], 1) +
          " · model " +
          fmt(f.model_ppm[j], 1) +
          " ppm";
      };
      picker.onchange();
    },
    points: f.bins.map((v) => ({
      x: v.phase,
      y: v.flux - (residual ? v.model : 0),
      err: v.error,
    })),
    lines: residual ? [] : [f.grid.map((x, j) => [x, f.curve[j]])],
    domain: [-0.15, 0.85],
    note:
      (residual ? "Binned residual" : "Corrected flux") +
      " in ppm by orbital phase. Eclipse A is excluded. Bars show bin errors. " +
      (residual ? "" : "The line fits individual exposures."),
    read: (_, i) => {
      const v = f.bins[i];
      return (
        "Phase " +
        fmt(v.phase, 5) +
        " · " +
        v.count +
        " samples · flux " +
        pm(v.flux, v.error, 1) +
        " · model " +
        fmt(v.model, 1) +
        " · difference " +
        fmt(v.flux - v.model, 1) +
        " ppm"
      );
    },
  });
  toggle(a);
  a.append(drill, h(q.name), p(parts[term], "readout"));
  if (q.reason) a.append(p(q.reason, "warn"));
  else
    a.append(
      list([
        ["Amplitude", pm(q.value, q.error, 2) + " ppm"],
        [
          "Omit one orbit",
          q.omission
            ? q.omission.map((v) => fmt(v, 1)).join(" to ") + " ppm"
            : "Unavailable",
        ],
        ["ΔBIC if omitted", fmt(q.gain)],
      ]),
    );
  for (const [i, r] of f.components.entries()) {
    choice(
      b,
      "term" + i,
      i === term,
      r.name,
      r.reason ? "Withheld" : pm(r.value, r.error, 1) + " ppm",
      r.reason ||
        (data.stable.includes(r.name)
          ? "Survives both baselines"
          : r.supported
            ? "Only this baseline"
            : "Weak or unstable"),
      () => (term = i),
    );
  }
  b.append(
    h("Coverage"),
    list([
      ["Fitted exposures", f.count],
      ["Sampled orbits", f.cycles],
      [
        "Stellar rotation",
        plan.rotation_days ? plan.rotation_days + " d" : "Untested",
      ],
      ["Reduced χ²", fmt(f.chi2 / f.dof)],
    ]),
  );
  if (!plan.rotation_days || f.chi2 / f.dof > 3)
    b.append(
      p(
        "Check rotation and unmodelled variability before interpreting these terms.",
        "warn",
      ),
    );
  links(b, "Eclipses");
}
const metricName = ["Depth", "Duration", "Timing offset"],
  unit = () => (measure ? " min" : " ppm");
function reading(r) {
  const v = r[metrics[measure]];
  return v ? pm(...v, measure ? 2 : 1) + unit() : "Unavailable";
}
function orbitMenus() {
  menu(
    "select",
    "Cycle",
    pairs.map((v) => "Cycle " + v.cycle),
    cycle,
    (i) => (cycle = i),
  );
}
function eclipseView() {
  const e = data.eclipses,
    [a, b] = split("Paired eclipses", "Depth order");
  headline(e.paired + " complete pairs", e.verdict);
  orbitMenus();
  menu("mode", "Measure", metricName, measure, (i) => (measure = i));
  if (!pairs.length) {
    a.append(p("No eclipse windows in range.", "warn"));
    links(b, "Phase");
    return;
  }
  const d = pairs[cycle];
  const key = metrics[measure];
  const pts = pairs.flatMap((v) =>
    [v.A, v.B].map((r, i) => ({
      x: r.cycle + (i ? plan.phase_b : 0),
      y: r[key]?.[0] ?? null,
      err: r[key]?.[1],
      r,
    })),
  );
  positions.set("pair", cycle * 2 + member);
  const details = el("div");
  trace(a, {
    key: "pair",
    points: pts,
    note:
      metricName[measure] +
      " in" +
      unit() +
      " by orbit. Circles show A and diamonds show B. Missing fits have no mark.",
    lines: [],
    read: (v) =>
      "Cycle " +
      v.r.cycle +
      " · " +
      v.r.label +
      " · " +
      (v.r.reason || reading(v.r)),
    onPick: (i) => {
      cycle = Math.floor(i / 2);
      member = i % 2;
      $("select").selectedIndex = cycle;
      const v = pairs[cycle];
      details.replaceChildren(
        h("Cycle " + v.cycle),
        list([
          ["A", v.A.reason || reading(v.A)],
          ["B", v.B.reason || reading(v.B)],
          ["Depth A − B", v.contrast ? pm(...v.contrast, 1) + " ppm" : "—"],
          ["B after A", v.phase ? pm(...v.phase, 5) + " cycles" : "—"],
        ]),
      );
    },
  });
  const circles = a.querySelectorAll(".plot circle");
  let j = 0;
  for (const v of pts) {
    if (v.y === null) continue;
    const m = circles[j++];
    if (v.r.label === "B") {
      const x = m.getAttribute("cx"),
        y = m.getAttribute("cy");
      m.before(
        mark(m.parentNode, "rect", {
          x: x - 3.4,
          y: y - 3.4,
          width: 6.8,
          height: 6.8,
          fill: "var(--accent)",
          transform: "rotate(45 " + x + " " + y + ")",
        }),
      );
      m.remove();
    }
  }
  a.append(details);
  links(a, "Measurements");
  b.append(
    p(
      e.contrast ? pm(...e.contrast, 1) + " ppm" : "No paired contrast",
      "reading",
    ),
    p(
      "Mean depth A − B. Phase labels stay fixed even when the depth order changes.",
    ),
  );
  if (!e.deeper)
    b.append(
      p(
        "Keep both primary assignments open. Check the half-period alternative when depths agree.",
        "warn",
      ),
    );
  for (const name of ["A", "B"]) {
    const r = e.summary[name];
    b.append(
      h(name + " · " + r.count + " measured"),
      list([
        ["Depth", r.depth ? pm(...r.depth, 1) + " ppm" : "—"],
        ["Duration", r.duration ? pm(...r.duration) + " min" : "—"],
        ["Timing offset", r.offset ? pm(...r.offset) + " min" : "—"],
      ]),
    );
  }
  b.append(
    p("A depth difference alone cannot identify the star being eclipsed."),
  );
  links(b, "Phase");
}
function measurements() {
  const [a, b] = split("Local eclipse fit", "Contact measurements");
  orbitMenus();
  menu("mode", "Eclipse", ["A", "B"], member, (i) => (member = i));
  if (!pairs.length) {
    headline("Measurement", "Unavailable");
    a.append(p("No eclipse windows in range.", "warn"));
    links(b, "Phase");
    return;
  }
  const pair = pairs[cycle],
    r = member ? pair.B : pair.A;
  headline(
    "Cycle " + pair.cycle + " · " + r.label,
    r.reason ? "Withheld" : pm(...r.depth, 1) + " ppm",
  );
  samples(
    a,
    r.times,
    r.ppm,
    r.model,
    r.cadences,
    "e" + cycle + "-" + member,
    plan.exposure_s / 60,
  );
  if (r.reason) b.append(p(r.reason, "warn"));
  b.append(
    list([
      ["Nominal BJD TDB", r.expected],
      ["Centre", r.bjd_tdb || "—"],
      ["Duration", r.duration ? pm(...r.duration) + " min" : "—"],
      ["Timing offset", r.offset ? pm(...r.offset) + " min" : "—"],
      ["Samples", r.times.length],
      ["Reduced χ²", fmt(r.reduced_chi2)],
    ]),
  );
  if (r.noise?.correlated)
    b.append(p("Baseline residuals are correlated.", "warn"));
  for (const [i, s] of [pair.A, pair.B].entries())
    choice(
      b,
      "side" + i,
      i === member,
      "Eclipse " + s.label,
      s.reason ? "Withheld" : fmt(s.depth[0], 1) + " ppm",
      s.reason || s.bjd_tdb + " BJD TDB",
      () => (member = i),
    );
  links(b, "Eclipses", "Phase");
}
const description = {
  Ring: "Inclined annulus and disk. A different chord or limb law can also change the wings.",
  "Extra dip":
    "A second translated dip is a shape test only. No satellite orbit has been fitted.",
  Spot: "A local brightening crosses the transit. Stellar activity can shift a timing estimate.",
  "Comparison light":
    "A second target shares this variation. Inspect background and detector motion.",
  "Trailing tail":
    "Slow recovery after the dip. Check recovery steps and stellar pulsations.",
  "Leading tail":
    "Slow decline before the dip. Check rotation, steps and background subtraction.",
  Recovery:
    "A sudden drop recovers exponentially. Check image motion and detector history.",
};
function profileView() {
  const v = data.visits[visit],
    f = v.fits[order],
    group = el("div", "", "options");
  const baseline = tab !== "Visits";
  menu(
    "select",
    "Visit",
    data.visits.map((r) => r.name),
    visit,
    (i) => (visit = i),
  );
  menu(
    "mode",
    "Trend",
    baseline && f ? baselines : [],
    order,
    (i) => (order = i),
  );
  headline(
    "Shape preference · both trends",
    v.reason ? "Withheld" : v.preference || "Inconclusive",
  );
  if (tab === "Visits") {
    const [a, b] = split("Independent visits", "Repeat evidence");
    for (const [i, u] of data.visits.entries()) {
      choice(
        group,
        "visit" + i,
        i === visit,
        u.name,
        u.preference || "—",
        u.reason ||
          u.fits
            .map((m) => baselines[m.order - 1] + " · " + m.leader)
            .join("   /   "),
        () => (visit = i),
      );
    }
    a.append(group);
    b.append(
      p(v.name + " · " + plan.visits[visit].bjd_tdb + " BJD TDB", "mini"),
    );
    for (const r of data.repeated)
      b.append(h(r.name), p(r.visits.join(" · "), "readout"));
    if (!data.repeated.length)
      b.append(p("No recurring unusual shape passed both baselines.", "warn"));
    b.append(
      p(
        "Repeated support counts distinct products and windows. A common instrument or stellar process can repeat too.",
      ),
    );
    links(b, "Profiles", "Sensitivity");
    return;
  }
  const sensitivity = tab === "Sensitivity",
    [a, b] = split(
      sensitivity ? "Changing the baseline" : v.name,
      sensitivity ? "Matched alternatives" : "Competing shapes",
    );
  if (!f) {
    a.append(p(v.reason, "warn"));
    links(b, "Visits");
    return;
  }
  const name = models.get(visit),
    q = f.rows.find((r) => r.name === name) || f.rows[0],
    t = v.table;
  const rival = v.fits[1 - order].rows.find((r) => r.name === q.name);
  if (v.sensitive)
    a.append(p("The conclusion changes with the baseline.", "warn"));
  if (sensitivity) {
    a.append(
      p(
        "Each line connects the score gap for the same model under linear and quadratic baselines. Shorter distances from zero are better.",
        "meta",
      ),
    );
    const all = Array.from(
      new Set(v.fits.flatMap((x) => x.rows.map((m) => m.name))),
    );
    const scale = Math.max(
      1,
      ...v.fits.flatMap((x) => x.rows.map((m) => Math.log1p(m.delta))),
    );
    for (const label of all) {
      const rows = v.fits.map((x) => x.rows.find((m) => m.name === label));
      const btn = el("button", "", "rule"),
        head = el("span", "", "read");
      head.append(
        el("strong", label),
        el("span", rows.map((r) => fmt(r?.delta, 1)).join(" → "), "value"),
      );
      btn.append(head);
      const svg = mark(btn, "svg", {
        viewBox: "0 0 330 36",
        class: "rail",
        "aria-hidden": "true",
      });
      const spans = rows.map((r, i) => [
        r ? 12 + (306 * Math.log1p(r.delta)) / scale : null,
        9 + 18 * i,
      ]);
      for (const [x, y] of spans)
        mark(svg, "line", {
          x1: 12,
          x2: 318,
          y1: y,
          y2: y,
          stroke: "var(--line)",
        });
      if (rows.every(Boolean))
        mark(svg, "line", {
          x1: spans[0][0],
          y1: 9,
          x2: spans[1][0],
          y2: 27,
          stroke: "var(--border)",
          "stroke-width": 2,
        });
      if (rows[0])
        mark(svg, "circle", {
          cx: spans[0][0],
          cy: 9,
          r: 4,
          fill: "var(--data)",
        });
      if (rows[1])
        mark(svg, "rect", {
          x: spans[1][0] - 4,
          y: 23,
          width: 8,
          height: 8,
          fill: "var(--accent)",
        });
      btn.id = "gap" + all.indexOf(label);
      btn.setAttribute("aria-pressed", q.name === label);
      btn.onclick = () => {
        models.set(visit, label);
        if (!rows[order]) order = 1 - order;
        render();
        $(btn.id).focus({ preventScroll: true });
      };
      group.append(btn);
    }
    a.append(
      p("Linear ●  →  Quadratic ■   ·   log(1 + score gap)", "mini"),
      group,
    );
  } else {
    a.append(p(q.name + " · " + baselines[order] + " baseline", "mini"));
    samples(
      a,
      t.times,
      t.ppm,
      q.model,
      t.cadences,
      "visit" + visit,
      plan.visits[visit].exposure_s / 60,
    );
    for (const [i, r] of f.rows.entries()) {
      choice(
        group,
        "model" + i,
        r === q,
        r.name,
        "Δ " + fmt(r.delta, 1),
        "Reduced χ² " + fmt(r.reduced) + " · " + r.trials + " trials",
        () => models.set(visit, r.name),
      );
    }
    b.append(
      p("Lower scores fit better after penalties for fitted terms and trials."),
      group,
    );
  }
  const details = sensitivity ? b : a;
  details.append(
    h(q.name),
    p(
      description[q.name] ||
        "Compare the same samples under the other baseline and examine the remaining structure.",
      "readout",
    ),
  );
  const width = plan.visits[visit].duration_min,
    params = q.params;
  const info = [
    ["Score gap", fmt(q.delta)],
    ["Other trend", rival ? "Δ " + fmt(rival.delta) : "Unavailable"],
    ["Lag correlation", fmt(q.lag, 3)],
  ];
  if (params.shift != null)
    info.push(["Centre shift", fmt(params.shift * width) + " min"]);
  if (params.decay)
    info.push(["Decay time", fmt(params.decay * width) + " min"]);
  if (params.outer)
    info.push(
      ["Outer radius", params.outer + " planet radii"],
      ["Tilt on sky", params.tilt + "°"],
    );
  if (params.separation)
    info.push(["Secondary offset", fmt(params.separation * width) + " min"]);
  for (const [i, val] of q.amplitudes.entries())
    info.push([
      i ? "Second scale" : "Scale",
      pm(val, q.errors[i], 2) + (q.name === "Comparison light" ? " ×" : " ppm"),
    ]);
  details.append(list(info));
  for (const outcome of v.fits)
    if (outcome.warnings.length)
      b.append(
        p(
          baselines[outcome.order - 1] + " · " + outcome.warnings.join(". "),
          "warn",
        ),
      );
  b.append(
    p(
      v.control
        ? "A matching comparison channel is included."
        : "No comparison channel supplied. Check for shared signals.",
    ),
  );
  links(b, ...tabs.filter((t) => t !== tab));
}
function render() {
  Array.from($("tabs").children).forEach((n, i) =>
    n.setAttribute("aria-pressed", tab === tabs[i]),
  );
  if (profiles) {
    profileView();
    const group = document.querySelector(".options"),
      active = group?.querySelector('[aria-pressed="true"]');
    if (active && active.offsetTop + active.offsetHeight > group.clientHeight)
      group.scrollTop =
        active.offsetTop - (group.clientHeight - active.offsetHeight) / 2;
    return;
  }
  ({ Phase: phaseView, Eclipses: eclipseView, Measurements: measurements })[
    tab
  ]();
}
document.title = plan.target + " · Orbital light";
$("title").textContent = plan.target;
$("stage").textContent =
  (profiles ? "Transit silhouettes" : "Orbital light") +
  " · " +
  plan.kind +
  " · BJD TDB";
$("context").textContent = profiles
  ? data.visits.length + " visits · two baseline choices · experimental"
  : plan.period_days +
    " d period · eclipse B at phase " +
    plan.phase_b +
    " · " +
    data.table.used +
    " exposures";
for (const t of tabs) {
  const btn = el("button", t);
  btn.onclick = () => go(t);
  $("tabs").append(btn);
}
$("theme").onchange = () =>
  (document.documentElement.dataset.theme = $("theme").value);
$("reset").onclick = () => {
  tab = tabs[0];
  order = visit = member = measure = term = cycle = 0;
  residual = false;
  positions.clear();
  models.clear();
  $("origin").open = false;
  render();
};
$("receipts").append(
  p("Study SHA-256 · " + data.input_sha256, "small"),
  p(
    "Use result.json for model coefficients, settings, exact readings and exclusions. Keep both files private.",
  ),
);
for (const r of profiles
  ? data.visits.flatMap((v) => [v.table, v.control]).filter(Boolean)
  : [data.table])
  $("receipts").append(
    p(
      r.observation +
        " · " +
        r.excluded +
        " excluded · SHA-256 " +
        r.table_sha256,
      "small",
    ),
  );
small.addEventListener("change", () => {
  const id = document.activeElement.id;
  render();
  if (id) $(id)?.focus({ preventScroll: true });
});
render();
