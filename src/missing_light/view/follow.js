"use strict";
const $ = (id) => document.getElementById(id),
  d = JSON.parse($("data").textContent),
  plan = d.plan,
  names = plan.scenarios?.map((x) => x.name) || [],
  narrow = matchMedia("(max-width:600px)"),
  views = d.actions
    ? d.history.length
      ? ["Outcomes", "Choices", "Original"]
      : ["Choices"]
    : d.searches
      ? ["Archive"]
      : d.totals
        ? ["Policies", "Replay"]
        : ["Clock", "Observers"];
let tab = views[0],
  mode = 0;
const selected = new Map(),
  previews = new Map(),
  points = new Map();
function el(tag, label = "", cls = "") {
  const n = document.createElement(tag);
  n.textContent = label;
  if (cls) n.className = cls;
  return n;
}
const p = (label, cls = "meta") => el("p", label, cls),
  h = (label) => el("h3", label),
  heading = (label) => el("h2", label);
const fmt = (v, n = 1) => (v == null ? "—" : Number(v).toFixed(n)),
  pct = (v) => (v == null ? "—" : fmt(100 * v) + "%"),
  pm = (v, s, u) => fmt(v) + " ± " + fmt(s) + " " + u;
function facts(list) {
  const dl = el("dl");
  for (const [k, v] of list) {
    const row = el("div");
    row.append(el("dt", k), el("dd", v ?? "—"));
    dl.append(row);
  }
  return dl;
}
function pair(title, other) {
  const root = el("div", "", "spread"),
    a = el("section"),
    b = el("section", "", "panel");
  a.append(heading(title));
  b.append(heading(other));
  root.append(a, b);
  $("study").replaceChildren(root);
  return [a, b];
}
function row(label, value) {
  const n = el("div", "", "read");
  n.append(el("strong", label), el("span", value, "value"));
  return n;
}
function track(a, b = null) {
  const t = el("span", "", "track"),
    value = b ?? a,
    low = b == null ? 0 : Math.min(a, b),
    width = b == null ? a : Math.abs(a - b);
  const bar = el("span", "", b == null ? "measure" : "measure delta");
  bar.style.left = 100 * low + "%";
  bar.style.width = 100 * width + "%";
  t.append(bar);
  if (b != null)
    for (const [k, c] of [
      [a, "pin was"],
      [value, "pin"],
    ]) {
      const mark = el("span", "", c);
      mark.style.left = 100 * k + "%";
      t.append(mark);
    }
  t.setAttribute("aria-hidden", "true");
  return t;
}
function compare(root, before, after) {
  root.append(p("Open circle · before. Solid dot · after. Same 0–100% scale."));
  for (let i = 0; i < names.length; i++) {
    const n = el("div", "", "cell");
    n.append(
      row(names[i], pct(before[i]) + " → " + pct(after[i])),
      track(before[i], after[i]),
    );
    root.append(n);
  }
}
function pick(labels, initial = 0) {
  const sel = $("select");
  $("selection").hidden = !labels.length;
  sel.replaceChildren(...labels.map((label, i) => new Option(label, i)));
  const idx = Math.max(
    0,
    Math.min(selected.get(tab) ?? initial, labels.length - 1),
  );
  sel.selectedIndex = idx;
  return idx;
}
function choose(i) {
  selected.set(tab, i);
  render();
}
function choice(parent, id, active, ...content) {
  const b = el("button", "", "rule");
  b.id = "row" + id;
  b.setAttribute("aria-pressed", active);
  b.append(...content);
  b.onclick = () => {
    choose(id);
    $("row" + id).focus({ preventScroll: true });
  };
  parent.append(b);
}
function setVerdict(lead, value) {
  $("lead").textContent = lead;
  $("verdict").textContent = value;
}
function limits(root, test) {
  root.append(h("Fixed-centre sensitivity"));
  if (!test.usable) {
    root.append(
      p(
        "Too few complete integrations or insufficient baseline. A quiet result cannot test the proposed depths.",
        "call",
      ),
    );
    return;
  }
  root.append(
    p(
      "Recovery chance for a 3σ dip. The limit is the largest fitted depth error giving 90% recovery with these timings.",
    ),
  );
  for (const v of test.limits) {
    const n = el("div", "", "cell");
    n.append(
      row(v.name, pct(v.power)),
      track(v.power),
      el(
        "span",
        fmt(v.loss_ppm) +
          " ppm diluted · " +
          (v.matched_ppm == null
            ? "90% unreachable"
            : "need ≤ " + fmt(v.matched_ppm) + " ppm"),
        "meta",
      ),
    );
    root.append(n);
  }
}
function choices() {
  const stage = tab === "Original" ? d.initial : d.modes[mode];
  const scores = stage.ranked;
  const [a, b] = pair("Information per hour", "Decision cost");
  setVerdict(
    "Next test by expected loss",
    stage.next_test || "Stop and " + stage.decision.action,
  );
  const i = pick(scores.map((v) => v.id));
  if (!scores.length) {
    a.append(p("No independent tests remain within this budget and schedule."));
    b.append(p("Current decision · " + stage.decision.action));
    return;
  }
  const v = scores[i],
    ref = scores.find((r) => r.id === stage.earliest),
    max = Math.max(...scores.map((r) => r.per_hour), 0.00001);
  a.append(
    p(
      "Expected bits per charged hour · longer lines separate more hypotheses per hour.",
    ),
  );
  if (tab === "Choices") {
    const desc = {
      Reference: "Supplied priors, clear chances and sensitivity.",
      "Equal priors":
        "Start with equal weights and replay any recorded evidence.",
      "Poor weather": "Each clear chance falls to 35% of its reference value.",
      "Low sensitivity":
        "Twice the planned depth error. Other tests are mixed halfway toward their average outcome rates.",
    };
    a.append(p(desc[stage.mode]));
    if (
      d.modes.some(
        (s) =>
          s.next_test !== stage.next_test ||
          s.decision.action !== stage.decision.action,
      )
    ) {
      a.append(
        p(
          "The decision or next test changes under other assumptions. Compare scenarios before acting.",
          "call",
        ),
      );
    }
  }
  for (const [j, score] of scores.entries()) {
    const action = d.actions.find((r) => r.id === score.id);
    choice(
      a,
      j,
      i === j,
      row(score.id, fmt(score.per_hour, 3)),
      track(score.per_hour / max),
      el(
        "span",
        action.method +
          " · " +
          fmt(action.hours, 2) +
          " h" +
          (score.id === stage.earliest ? " · earliest" : "") +
          (score.id === stage.next_test ? " · loss choice" : ""),
        "meta",
      ),
    );
  }
  if (ref)
    a.append(
      p(
        "Earliest feasible option · " +
          ref.id +
          " returns " +
          fmt(ref.per_hour, 3) +
          " bits/h.",
      ),
    );
  a.append(
    h("Current decision"),
    facts([
      ["Action", stage.decision.action],
      ["Retain mass", pct(stage.decision.retain_mass)],
      ["Entropy", fmt(stage.entropy, 3) + " bits"],
      ["Expected loss", fmt(stage.decision.loss, 3)],
      [
        "Budget left",
        fmt(plan.cost.budget_h - (tab === "Original" ? 0 : d.spent), 2) + " h",
      ],
    ]),
  );
  const action = d.actions.find((r) => r.id === v.id);
  b.replaceChildren(
    heading(v.id),
    p(action.method + " · " + stage.mode, "hi"),
    facts([
      ["Expected information", fmt(v.bits, 3) + " bits"],
      ["Bits per usable hour", fmt(v.per_usable, 3)],
      ["Net loss avoided", fmt(v.net, 3)],
      ["Chance decision changes", pct(v.switch)],
    ]),
    p(
      "The next test gives the largest positive one-step reduction in expected loss after paying for time. The score ignores future opportunities.",
      "call",
    ),
  );
  const closes = scores
    .filter((r) => r.id !== action.id && action.closes.includes(r.id))
    .map((r) => r.id);
  if (closes.length) b.append(p("Also closes · " + closes.join(", "), "hi"));
  const select = el("select");
  select.id = "branch";
  select.setAttribute("aria-label", "Possible result");
  for (const branch of v.branches)
    select.add(
      new Option(branch.outcome + " · " + pct(branch.chance), branch.outcome),
    );
  const saved = previews.get(v.id);
  if (saved !== undefined) select.value = saved;
  else select.selectedIndex = v.branches.findIndex((r) => r.chance > 0);
  const details = el("div");
  select.onchange = () => {
    const next = v.branches[select.selectedIndex];
    previews.set(v.id, next.outcome);
    details.replaceChildren();
    if (next.chance === 0) {
      details.append(p("This result has zero assigned probability."));
      return;
    }
    details.append(p("If returned · " + next.decision.action, "hi"));
    compare(details, stage.weights, next.weights);
  };
  select.onchange();
  b.append(h("Preview an outcome"), select, details);
  if (action.test) {
    const src = plan.tests.find((x) => x.id === v.id).window;
    b.append(
      h("Observation"),
      p(src.aperture + " · " + src.band + " · " + src.bjd_tdb + " BJD TDB"),
      p(action.test.counts.join(" / ") + " frames before, inside and after"),
    );
    const stress = stage.mode === "Low sensitivity";
    b.append(
      p(
        "Planned depth error · " +
          (action.test.usable
            ? fmt(action.test.error_ppm * (stress ? 2 : 1)) + " ppm"
            : "Withheld"),
      ),
    );
    limits(b, {
      ...action.test,
      limits: action.test.limits.map((l) => ({
        ...l,
        power: stress ? l.faint : l.power,
      })),
    });
  }
}
function trace(root, w, data, key) {
  if (!data.times.length) {
    root.append(p("No usable exposures in the selected interval.", "call"));
    return;
  }
  const node = el("div", "", "trace");
  function mark(host, tag, attrs, txt = "") {
    const obj = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(attrs)) obj.setAttribute(k, v);
    obj.textContent = txt;
    host.append(obj);
    return obj;
  }
  const W = narrow.matches ? 360 : 694,
    H = narrow.matches ? 247 : 282,
    L = 70,
    R = W - 10,
    B = H - 40;
  const svg = mark(node, "svg", {
    viewBox: "0 0 " + W + " " + H,
    role: "img",
    "aria-label":
      "Flux in parts per million by minutes from prediction, with nominal duration shaded. Exact readings on the slider.",
  });
  const [lo, hi] = data.limits_min,
    half = w.duration_min / 2,
    low = Math.min(0, ...data.ppm),
    high = Math.max(0, ...data.ppm),
    span = Math.max(1, high - low);
  const x = (t) => L + ((R - L) * (t - lo)) / (hi - lo),
    y = (v) => 18 + ((B - 32) * (high - v)) / span;
  const line = (x1, y1, x2, y2, c, dash = "") =>
    mark(svg, "line", {
      x1,
      x2,
      y1,
      y2,
      stroke: "var(--" + c + ")",
      "stroke-dasharray": dash,
    });
  const label = (a, b, t, anchor = "end") =>
    mark(svg, "text", { x: a, y: b, "text-anchor": anchor }, t);
  mark(svg, "rect", {
    x: x(Math.max(lo, -half)),
    y: 6,
    width: Math.max(0, x(Math.min(hi, half)) - x(Math.max(lo, -half))),
    height: B - 6,
    fill: "var(--data)",
    opacity: 0.12,
  });
  for (let i = 0; i <= 4; i++) {
    const v = high - (i * span) / 4;
    line(L, y(v), R, y(v), "line");
    label(
      L - 9,
      y(v) + 4,
      Math.abs(v) > 999999 ? v.toExponential(1) : fmt(v, 0),
    );
  }
  line(L, y(0), R, y(0), "border", "4 4");
  for (let i = 0; i <= 4; i++)
    label(
      L + ((R - L) * i) / 4,
      B + 23,
      fmt(lo + ((hi - lo) * i) / 4, 0),
      !i ? "start" : i === 4 ? "end" : "middle",
    );
  for (let i = 0; i < data.times.length; i++) {
    const px = x(data.times[i]),
      py = y(data.ppm[i]);
    mark(svg, "circle", {
      cx: px,
      cy: py,
      r: data.times.length < 160 ? 2.45 : 1.8,
      fill: "var(--data)",
      opacity: 0.9,
    });
  }
  const hair = line(0, 6, 0, B, "accent", "3 3"),
    dot = mark(svg, "circle", {
      r: 5,
      stroke: "var(--base)",
      fill: "var(--accent)",
    });
  const slider = el("input");
  slider.type = "range";
  slider.id = "sample";
  slider.setAttribute("aria-label", "Retained exposure");
  slider.min = 0;
  slider.max = data.times.length - 1;
  slider.value =
    points.get(key) ??
    data.times.reduce(
      (j, t, i) => (Math.abs(t) < Math.abs(data.times[j]) ? i : j),
      0,
    );
  const read = el("output", "", "value");
  read.htmlFor.add("sample");
  slider.oninput = () => {
    const i = Number(slider.value),
      t = data.times[i],
      px = x(t);
    points.set(key, i);
    hair.setAttribute("transform", "translate(" + px + " 0)");
    dot.setAttribute("cx", px);
    dot.setAttribute("cy", y(data.ppm[i]));
    read.textContent =
      "Cadence " +
      data.cadences[i] +
      " · " +
      fmt(t, 3) +
      " min · " +
      fmt(data.ppm[i]) +
      " ppm";
    slider.setAttribute("aria-valuetext", read.textContent);
  };
  svg.onclick = (e) => {
    const r = svg.getBoundingClientRect(),
      px = ((e.clientX - r.left) * W) / r.width;
    slider.value = data.times.reduce(
      (j, t, i) =>
        Math.abs(x(t) - px) < Math.abs(x(data.times[j]) - px) ? i : j,
      0,
    );
    slider.oninput();
  };
  slider.oninput();
  node.append(slider, read);
  root.append(
    p(w.aperture + " · " + w.band + " · " + w.bjd_tdb + " BJD TDB", "hi"),
    p(
      "Relative flux (ppm) · minutes from prediction. Shading spans the nominal transit. Only retained samples are plotted.",
    ),
    node,
    p(
      data.times.length +
        " retained · " +
        data.excluded +
        " excluded in window · " +
        data.untimed +
        " without times in table",
    ),
  );
}
function archive() {
  const i = pick(d.searches.map((r) => r.id)),
    s = d.searches[i],
    f = s.best,
    t = s.test;
  const [a, b] = pair(s.id, "Search evidence");
  setVerdict("Exploratory screen", s.status);
  trace(a, s.window, s.data, i);
  a.append(h("Other windows"));
  d.searches.forEach((v, j) => choice(a, j, i === j, row(v.id, v.status)));
  if (f)
    b.append(
      facts([
        ["Best shift", fmt(f.shift_min) + " min"],
        ["Depth", pm(f.depth_ppm, f.error_ppm, "ppm")],
        ["Local score", fmt(f.z, 2) + " σ"],
        ["Trial count", s.trials],
        [
          "Adjusted tail bound",
          s.bound === 0 ? "Below numeric range" : s.bound.toPrecision(3),
        ],
      ]),
      p(
        "The search accounts for the requested grid across all windows. A local dip alone cannot establish its source or physical cause.",
        "call",
      ),
    );
  b.append(
    h("At the declared centre"),
    p(t.counts.join(" / ") + " complete samples before, inside and after."),
    p(
      t.usable ? pm(t.depth_ppm, t.error_ppm, "ppm") : "Measurement withheld",
      "hi",
    ),
  );
  limits(b, t);
}
function outcomes() {
  const i = pick(
      d.history.map((r) => r.id),
      d.history.length - 1,
    ),
    r = d.history[i],
    source = plan.tests.find((t) => t.id === r.id);
  const [a, b] = pair(r.id, "Support after this visit");
  setVerdict("Recorded result", r.status);
  a.append(p(r.note, "hi"));
  if (r.measured) {
    trace(a, source.window, r.data, i);
    a.append(
      p(
        r.measured.usable
          ? "Fixed prediction · " +
              pm(r.measured.depth_ppm, r.measured.error_ppm, "ppm") +
              " · " +
              fmt(r.measured.z, 2) +
              " σ"
          : "Insufficient coverage for the planned test.",
        "call",
      ),
    );
    limits(a, r.measured);
  } else a.append(p(r.result, "call"));
  compare(b, r.before, r.after);
  b.append(
    p(
      r.disfavoured.length
        ? "Reduced support · " + r.disfavoured.join(", ")
        : "No reduction in support.",
      "hi",
    ),
    p(
      r.status === "Shared mismatch"
        ? "Every model predicted at least 90% recovery. Recheck the observation and the assumptions before relying on these relative weights."
        : "Weights compare only the proposed explanations. A missed event can still be compatible with the signal.",
    ),
    h("History"),
  );
  d.history.forEach((v, j) => choice(b, j, i === j, row(v.id, v.status)));
  b.append(p("Parent receipt · " + r.forecast, "small"));
}

function timing() {
  const i = pick(d.epochs.map((r) => "Cycle " + r.cycle));
  const [a, b] = pair(
    tab === "Clock" ? "Observed minus predicted" : "Observer checks",
    "Cycle " + d.epochs[i].cycle,
  );
  setVerdict("Shared ephemeris", d.revision ? "Revised" : "Withheld");
  for (const reason of d.flags) a.append(p(reason, "call"));
  if (tab === "Clock") {
    const extent = Math.max(
      1,
      ...d.epochs.map((r) => Math.abs(r.oc_min) + r.error_min),
    );
    a.append(
      p(
        "Open circle · reference clock. Solid dot · pooled centre. Range ±" +
          fmt(extent) +
          " minutes.",
      ),
    );
    for (const [j, e] of d.epochs.entries())
      choice(
        a,
        j,
        i === j,
        row("Cycle " + e.cycle, pm(e.oc_min, e.error_min, "min")),
        track(0.5, 0.5 + (0.5 * e.oc_min) / extent),
      );
  } else {
    a.append(
      p(
        "Pair offsets subtract the second clock from the first at shared cycles.",
      ),
    );
    for (const o of d.offsets)
      a.append(
        facts([
          [o.first + " − " + o.second, pm(o.offset_min, o.error_min, "min")],
          ["Shared cycles", o.count],
        ]),
      );
    if (!d.offsets.length) a.append(p("No overlapping observer pair."));
    a.append(
      p(
        d.duplicates +
          " duplicates flagged. A shared bias can escape these checks.",
        "call",
      ),
    );
  }
  const e = d.epochs[i];
  b.append(
    p(
      e.count +
        " independent submissions · " +
        pm(e.oc_min, e.error_min, "min"),
      "hi",
    ),
  );
  for (const r of d.records.filter((r) => r.cycle === e.cycle)) {
    b.append(
      h(r.observer + " · " + r.telescope + " · " + r.band),
      p(r.bjd_tdb + " BJD TDB · " + pm(r.oc_min, r.error_min, "min"), "value"),
      p("Comparisons · " + r.comparisons.join(", ") + " · Source " + r.source),
    );
    if (r.issue) b.append(p(r.issue, "call"));
  }
  const v = d.revision;
  if (v)
    b.append(
      h("Revised forecast"),
      facts([
        ["Pivot cycle", v.pivot],
        ["Epoch · BJD TDB", v.epoch],
        ["Period", fmt(v.period_days, 8) + " d"],
        ["χ² / degrees of freedom", fmt(v.chi2, 2) + " / " + v.dof],
        ["Cycle " + v.prediction.cycle, v.prediction.bjd_tdb],
        ["Conditional error", fmt(v.prediction.sigma_min, 3) + " min"],
      ]),
    );
  else
    b.append(
      p(
        "The original clock remains in force. Resolve the issues before combining timings.",
        "call",
      ),
    );
}
function policies() {
  const summary = tab === "Policies";
  const i = pick(summary ? [] : d.cases.map((c) => c.system));
  const [a, b] = pair(
    summary ? "Paired diagnostic cost" : "Diagnostic paths",
    summary ? "Consequences" : "Recorded outcomes",
  );
  setVerdict("Paired systems", d.cases.length);
  if (summary) {
    const max = Math.max(...d.totals.map((r) => r.mean_loss), 0.0001);
    a.append(
      p("Mean loss per system, including observing time. Shorter is better."),
    );
    for (const t of d.totals) {
      const wrap = el("div", "", "cell");
      wrap.append(
        row(t.policy, fmt(t.mean_loss, 3)),
        track(t.mean_loss / max),
        p(
          fmt(t.mean_hours, 2) +
            " h per system · difference from adaptive " +
            fmt(t.paired_difference, 3) +
            " ± " +
            fmt(t.paired_se, 3) +
            " SE",
        ),
      );
      a.append(wrap);
      b.append(
        h(t.policy),
        facts([
          ["False dismissals", t.false_dismiss],
          ["False retentions", t.false_keep],
          ["Deferred", t.deferred],
        ]),
      );
    }
    const c = plan.cost;
    a.append(
      p(
        "Losses · false dismissal " +
          c.false_dismiss +
          ", false retention " +
          c.false_keep +
          ", deferral " +
          c.defer +
          ", observing hour " +
          c.per_hour +
          ". The paired standard error describes these supplied cases only.",
        "call",
      ),
    );
  } else {
    const c = d.cases[i];
    a.append(p(c.system + " · truth " + c.truth, "hi"));
    for (const [key, r] of Object.entries(c.runs)) {
      a.append(
        h(key + " · " + r.decision),
        p(fmt(r.hours, 2) + " h · loss " + fmt(r.loss, 2)),
        p(
          r.trace.map((v) => v.id).join(" → ") || "Stopped before testing",
          "call",
        ),
      );
    }
    b.append(
      facts(Object.entries(c.outcomes)),
      p(
        "Each path uses only the outcomes of the tests it selects. Truth is reserved for scoring.",
      ),
    );
  }
}
function render() {
  $("mode").selectedIndex = mode;
  $("assumptions").hidden = tab !== "Choices";
  for (const n of $("tabs").children)
    n.setAttribute("aria-pressed", n.textContent === tab);
  if (tab === "Choices" || tab === "Original") choices();
  else if (tab === "Outcomes") outcomes();
  else if (tab === "Archive") archive();
  else if (d.records) timing();
  else policies();
}
$("title").textContent = plan.target;
document.title = plan.target + " · Follow-up evidence";
$("stage").textContent = "Follow-up · " + d.mode + " · " + plan.kind;
$("context").textContent = d.actions
  ? "Scenario comparison · charged time includes failed visits"
  : d.searches
    ? "Archival photometry · local exploratory search"
    : d.records
      ? "Combined transit times · BJD TDB"
      : "Decision replay · experimental";
for (const label of views) {
  const btn = el("button", label);
  btn.onclick = () => {
    tab = label;
    render();
  };
  $("tabs").append(btn);
}
for (const [i, v] of (d.modes || []).entries())
  $("mode").add(new Option(v.mode, i));
$("mode").onchange = () => {
  const key = d.modes[mode].ranked[$("select").selectedIndex]?.id;
  mode = $("mode").selectedIndex;
  selected.set(
    tab,
    d.modes[mode].ranked.findIndex((r) => r.id === key),
  );
  render();
};
$("select").onchange = () => choose($("select").selectedIndex);
$("theme").onchange = () =>
  (document.documentElement.dataset.theme = $("theme").value);
$("reset").onclick = () => {
  mode = 0;
  tab = views[0];
  selected.clear();
  points.clear();
  previews.clear();
  $("origin").open = false;
  render();
};
for (const [label, key] of [
  ["Input", "input_sha256"],
  ["Parent forecast", "parent"],
  ["Forecast", "forecast"],
])
  if (d[key]) $("receipts").append(p(label + " SHA-256 · " + d[key], "small"));
$("receipts").append(
  p("See result.json for the full numerical record. Keep these files private."),
);
narrow.addEventListener("change", () => {
  if (tab === "Archive" || tab === "Outcomes") render();
});
render();
