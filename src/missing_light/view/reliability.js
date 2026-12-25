"use strict";
const $ = (id) => document.getElementById(id),
  put = (id, v) => ($(id).textContent = v);
const d = JSON.parse($("data").textContent);
const fmt = (n, p = 2) =>
  n == null
    ? "—"
    : (Math.abs(n) < 0.5 * 10 ** -p ? 0 : n).toLocaleString("en-US", {
        maximumFractionDigits: p,
      });
const axis = (v, p = 1) => {
  const n = Math.abs(v);
  return n >= 99999
    ? v.toExponential(0).replace("+", "")
    : n >= 1000
      ? String(Math.round(v))
      : fmt(v, p);
};
const cap = (s) => s[0].toUpperCase() + s.slice(1);
function append(id, tag, message) {
  const node = document.createElement(tag);
  node.textContent = message;
  $(id).append(node);
  return node;
}
function mark(svg, tag, attrs, text = "") {
  const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
  Object.entries(attrs).forEach(([k, v]) => element.setAttribute(k, v));
  element.textContent = text;
  svg.append(element);
  return element;
}
function line(svg, d, stroke = "var(--line)", width = 1, dash = "none") {
  if (d)
    mark(svg, "path", {
      d,
      fill: "none",
      stroke,
      "stroke-width": width,
      "stroke-dasharray": dash,
    });
}

const chart = $("chart"),
  choice = $("choice"),
  cursor = $("cursor"),
  blue = "var(--data)",
  orange = "var(--accent)";
let choose,
  paint,
  points = [];
const range = (v, p = 4) =>
  v
    ? fmt(v[1], p) + " (" + fmt(v[0], p) + " – " + fmt(v[2], p) + ")"
    : "Unavailable";
const pct = (x) => (x == null ? "Unavailable" : fmt(x * 100, 2) + "%");
function fact(name, value) {
  const row = append("facts", "div", "");
  for (const [tag, x] of [
    ["dt", name],
    ["dd", value],
  ]) {
    const c = document.createElement(tag);
    c.textContent = x;
    row.append(c);
  }
}
function explain(name, lines, open = false) {
  const section = append("review", "details", "");
  section.open = open;
  const title = document.createElement("summary");
  title.textContent = name;
  section.append(title);
  for (const line of lines) {
    const p = document.createElement("p");
    p.textContent = line;
    section.append(p);
  }
}
function source(...lines) {
  for (const x of lines) append("source", "p", x);
}
function header(subject, title, scope, lens) {
  put("target", subject);
  put("title", title);
  put("scope", scope);
  put("lens", lens);
}
function headline(name, value, caption) {
  put("metric", name);
  put("measure", value);
  put("denom", caption);
}
function controls(names, index = 0) {
  if (!names.length) return;
  $("analysis").hidden = false;
  names.forEach((name, i) => choice.add(new Option(name, i)));
  choice.selectedIndex = Math.max(0, index);
  choice.disabled = names.length < 2;
  choice.onchange = () => refresh(true);
  refresh(true);
}
function refresh(reset) {
  put("review", "");
  put("facts", "");
  put("stamp", "");
  put("caution", "");
  put("status", "");
  points = [];
  paint = null;
  chart.replaceChildren();
  chart.hidden = true;
  $("step").hidden = true;
  choose(choice.selectedIndex, reset);
}
function start(name, count, initial, reset) {
  chart.hidden = false;
  $("step").hidden = count < 2;
  put("stepName", name);
  cursor.max = Math.max(0, count - 1);
  if (reset) cursor.value = initial;
  draw();
}
function draw() {
  if (!paint || chart.hidden || !chart.clientWidth) return;
  const w = chart.clientWidth,
    h = chart.clientHeight;
  chart.setAttribute("viewBox", "0 0 " + w + " " + h);
  chart.replaceChildren();
  points = [];
  paint(w, h, Number(cursor.value));
  cursor.setAttribute("aria-valuetext", $("stamp").textContent);
}
function label(x, y, v, anchor = "start") {
  mark(chart, "text", { x, y, "text-anchor": anchor }, v);
}
function point(x, y, i, selected, high = false) {
  points.push({ x, y, i });
  if (high)
    mark(chart, "rect", {
      x: x - 3,
      y: y - 3,
      width: 6,
      height: 6,
      fill: orange,
    });
  else mark(chart, "circle", { cx: x, cy: y, r: 3, fill: blue });
  if (selected)
    mark(chart, "circle", {
      cx: x,
      cy: y,
      r: 7,
      stroke: "var(--ink)",
      fill: "none",
      "stroke-width": 1.5,
    });
}
chart.onclick = (e) => {
  if (!points.length) return;
  const r = chart.getBoundingClientRect(),
    dist = (p) =>
      (p.x - e.clientX + r.left) ** 2 + (p.y - e.clientY + r.top) ** 2;
  cursor.value = points.reduce((a, b) => (dist(a) < dist(b) ? a : b)).i;
  draw();
};
cursor.oninput = draw;
$("guide").onclick = () => $("method").showModal();
$("method").querySelector("button").onclick = () => $("method").close();
$("theme").onchange = () =>
  (document.documentElement.dataset.theme = $("theme").value);

function replay() {
  const peak = d.observed.maximum;
  header(
    d.target,
    "Noise and the strongest peak",
    d.periods +
      " periods · " +
      d.branches.join(" / ") +
      " · " +
      d.requested_trials +
      " trials per model",
    "Noise model",
  );
  source(
    "Each trial repeats the same periodic search, including all declared processing branches. Its maximum is the largest leading score across branches, before any human review. A noise or variability warning does not remove a peak.",
    "The independent null uses the supplied errors. Overlapping residual blocks use the observed run, including possible signals. A block never crosses a sector or a gap. Results depend on the sampling model and declared search.",
    "Count ties as exceedances. The corrected rank uses (hits + 1) / (trials + 1). Wilson limits describe finite count uncertainty. Neither quantity is a planet probability.",
    "Seed " + d.seed + " · input " + d.specification,
  );
  if (peak == null) {
    headline("Search", "Withheld", d.status);
    put(
      "status",
      "No eligible periodic phase. Check sampling and period bounds.",
    );
    return;
  }
  choose = (i, reset) => {
    const g = d.nulls[i],
      tail = g.tail;
    put(
      "note",
      "Observed " +
        fmt(peak, 3) +
        " · " +
        d.observed.winner +
        " branch · threshold " +
        fmt(d.threshold),
    );
    put("panel", "Ranked search maxima");
    put("subtitle", "Tail evidence");
    put(
      "scale",
      "Score by rank · dashed rule marks the observation · squares reach or exceed it",
    );
    if (!tail) {
      headline("Trial rank", "Withheld", g.status);
      put(
        "scale",
        "Every segment needs variable data and at least two full blocks.",
      );
      put("status", g.status);
      return;
    }
    headline(
      "Corrected rank",
      fmt(tail.rank, 6),
      tail.exceedances + " of " + tail.trials + " at or above observation",
    );
    fact("Finest rank", fmt(tail.resolution, 6));
    fact("95% exceedance interval", tail.wilson95.map(pct).join(" – "));
    fact("Above or at threshold", g.crossings + " / " + tail.trials);
    fact("Observation", fmt(peak, 3));
    put(
      "caution",
      g.block
        ? "A residual block may contain a real transit. Interpret this as a stress test."
        : "White Gaussian draws assume the quoted errors and independent samples.",
    );
    put(
      "status",
      tail.exceedances
        ? "Results apply to this search and noise model only."
        : "Zero exceedances still leave a finite upper limit.",
    );
    explain(
      "Observed branches",
      d.observed.branches.map(
        (b) =>
          b.branch +
          " · " +
          fmt(b.peak.score, 3) +
          " · " +
          fmt(b.peak.period, 7) +
          " d · " +
          b.status,
      ),
      true,
    );
    explain(
      "Single-branch tails",
      g.branch_tails.map(
        (t) =>
          t.branch +
          " · " +
          t.exceedances +
          " / " +
          t.trials +
          " · rank " +
          fmt(t.rank, 6),
      ),
    );
    const sorted = [...g.results].sort((a, b) => a.maximum - b.maximum);
    const control = append("panel", "button", "Show full scale");
    control.id = "extent";
    let zoom = peak > 3 * sorted.at(-1).maximum;
    control.onclick = () => {
      zoom = !zoom;
      draw();
    };
    chart.setAttribute(
      "aria-label",
      "Ordered null maxima against the observed score. Use the trial slider to inspect each branch.",
    );
    paint = (w, h, index) => {
      const low = sorted[0].maximum,
        high = sorted.at(-1).maximum;
      const pad = Math.max(0.01, (high - low) * 0.12);
      const hi = zoom ? high + pad : Math.max(peak, high),
        lo = zoom ? low - pad : Math.min(0, peak, low);
      control.textContent = zoom ? "Show full scale" : "Focus on trials";
      control.setAttribute("aria-pressed", String(zoom));
      const outside = peak > hi || peak < lo;
      put(
        "scale",
        "Score by rank · squares reach or exceed the observation · " +
          (outside
            ? "observation " +
              fmt(peak, 3) +
              (peak > hi ? " above view ↑" : " below view ↓")
            : "dashed rule marks the observation"),
      );
      const y = (v) => h - 34 - ((h - 66) * (v - lo)) / (hi - lo || 1);
      const x = (j) => 49 + ((w - 65) * j) / Math.max(1, sorted.length - 1);
      for (let a = 0; a <= 4; a++) {
        const v = lo + ((hi - lo) * a) / 4;
        line(chart, "M48 " + y(v) + "H" + (w - 10));
        label(42, y(v) + 4, axis(v, 1), "end");
      }
      if (!outside)
        line(chart, "M48 " + y(peak) + "H" + (w - 10), orange, 1.7, "6 4");
      line(chart, "M" + x(index) + " 18V" + (h - 26), "var(--dim)", 1, "2 4");
      sorted.forEach((r, j) =>
        point(x(j), y(r.maximum), j, j === index, r.maximum >= peak),
      );
      label(48, h - 6, "Lowest");
      label(w - 10, h - 6, "Highest", "end");
      const r = sorted[index];
      put(
        "stamp",
        "Trial " +
          (r.trial + 1) +
          " · " +
          r.branches
            .map((b) => b.branch + " " + fmt(b.peak.score, 3))
            .join(" / "),
      );
    };
    start("Rank", sorted.length, sorted.length - 1, reset);
  };
  controls(d.nulls.map((n) => n.label));
}

function fit() {
  const a = d.assumptions;
  header(
    d.target,
    "How stable is the fit?",
    d.clock.origin +
      " clock · " +
      fmt(d.clock.period_days, 7) +
      " d · " +
      d.coverage.filter((x) => x.rows).length +
      " usable visits",
    "Error model · light fraction",
  );
  source(
    "The physical fit holds each visit time fixed after alignment. Compare independent errors with one specified exponential covariance using the quoted uncertainties. Each has its own joint geometry fit.",
    "The reference curve shows the median whitened residual at each sample. The shaded band spans ±1 innovation unit. The predictive check tests residual energy, absolute lag and cumulative excursion on replicated observations. Flags can occur by chance.",
    "Grid resolution and repeat draws check numerical stability separately from predictive agreement. Assumption weights are supplied externally. Prior sensitivity and the paired host budget do not validate a planet.",
    "Input " +
      d.specification +
      " · seed " +
      d.seed +
      " · epoch " +
      d.clock.epoch +
      " JD TDB",
  );
  if (a.reference)
    source(
      a.reference + " · " + a.state + " · " + a.sha256,
      ...a.components.map(
        (c) =>
          c.host +
          " · " +
          fmt(c.radius_solar, 5) +
          " solar radii · fraction " +
          fmt(c.fraction, 5) +
          " · weight " +
          fmt(c.weight, 5),
      ),
    );
  if (a.ranking)
    source(
      a.ranking.reference,
      ...a.ranking.hypotheses.map(
        (h) =>
          h.id +
          " · log evidence " +
          fmt(h.log_evidence, 5) +
          " · weight " +
          fmt(h.weight, 5),
      ),
    );
  if (!d.fits.length) {
    headline("Geometry", "Withheld", d.status);
    put("status", "No complete visit with support on both sides.");
    return;
  }
  let cycle = null;
  choose = (i, reset) => {
    const f = d.fits[i];
    put("note", "Compare error assumptions on the same exposures and clock.");
    put("subtitle", "Joint geometry");
    put("panel", "Residual sequence");
    if (!f.intervals) {
      headline("Geometry", "Withheld", f.status);
      put("scale", "The gain over a line fell below the support threshold.");
      put("status", f.status);
      return;
    }
    const intervals = f.intervals,
      visits = f.predictive.visits,
      k = intervals.marginal.k;
    headline(
      "Radius ratio",
      fmt(k[1], 5),
      fmt(k[0], 5) + " – " + fmt(k[2], 5) + " · marginal 95%",
    );
    put(
      "scale",
      "Whitened residual · time from mid-transit in hours · band spans ±1",
    );
    put(
      "status",
      f.warnings.join(" · ") || "No diagnostic flag in this conditional fit.",
    );
    for (const [name, key] of [
      ["Radius ratio", "k"],
      ["Impact", "b"],
      ["Duration · h", "hours"],
      ["Scaled axis", "axis"],
    ])
      fact(name, intervals.joint[key].map((v) => fmt(v, 4)).join(" – "));
    put(
      "caution",
      "Envelope of the central " +
        pct(intervals.mass) +
        " of paired draws. Bounds alone can enclose unlikely combinations.",
    );
    explain(
      "Competing paths",
      f.families.map(
        (p) =>
          p.name +
          " · weight " +
          pct(p.weight) +
          " · Δχ² " +
          fmt(p.delta) +
          " · best k " +
          fmt(p.model.k, 5),
      ),
      true,
    );
    explain(
      "Predictive checks · " + f.predictive.replicas + " replicas",
      visits.map(
        (v) =>
          "Cycle " +
          v.cycle +
          " · " +
          Object.entries(v.metrics)
            .map(([name, m]) => name + " tail " + fmt(m.tail, 3))
            .join(" · ") +
          (v.flagged ? " · Check residuals" : ""),
      ),
    );
    explain(
      "Interval stability · " +
        fmt(f.effective_cells, 1) +
        " effective grid cells",
      Object.entries(f.checks).map(
        ([p, c]) =>
          p +
          " · median shift after refinement " +
          fmt(c.grid_shift, 6) +
          " · repeat draws " +
          fmt(c.draw_shift, 6) +
          " · 95% width " +
          fmt(c.width, 6),
      ),
    );
    explain("Depth · conditional 95% in ppm", [
      "Fixed path " + range(f.depth.interval, 1),
      ...f.depth.blocks.map(
        (b) =>
          "Block " + b.size + " · " + range(b.interval, 1) + " · " + b.status,
      ),
      "Instantaneous model " +
        fmt(f.sensitivity.instant_ppm, 1) +
        " · fixed baseline slope " +
        fmt(f.sensitivity.fixed_slope_ppm, 1),
    ]);
    const budget = d.budgets.find((b) => b.tau_min === f.tau_min).budget;
    explain(
      "Host uncertainty · all light fractions",
      budget
        ? [
            "Variance of log radius " +
              fmt(budget.variance, 7) +
              " · ignoring cross terms " +
              fmt(budget.diagonal, 7),
            "Within hosts " +
              fmt(budget.within, 7) +
              " · between hosts " +
              fmt(budget.between, 7),
            ...budget.hosts.map(
              (v) =>
                v.host +
                " · " +
                pct(v.weight) +
                " · geometric mean " +
                fmt(v.geometric_mean_earth, 3) +
                " R⊕",
            ),
            "Covariance rows in order of apparent size, stellar radius and dilution",
            ...budget.covariance.map(
              (r, j) =>
                budget.terms[j] + " · " + r.map((x) => fmt(x, 7)).join(" / "),
            ),
          ]
        : [
            "Supply paired stellar estimates. Each light fraction needs a supported fit.",
          ],
    );
    if (a.ranking) {
      const r = a.ranking;
      explain("Prior challenges · independent hypotheses", [
        "Starting shares · " +
          Object.entries(r.baseline.shares)
            .map(([k, v]) => k + " " + pct(v))
            .join(" / "),
        "Path from 0 to 1 interpolates the logarithm of each supplied odds multiplier.",
        ...r.changes.map(
          (c) =>
            c.name +
            " · " +
            (c.reversal ? "lead changes" : "no reversal") +
            " · " +
            c.regions
              .map(
                (t) =>
                  fmt(t.start, 3) +
                  "–" +
                  fmt(t.stop, 3) +
                  " " +
                  t.leaders.join(" / "),
              )
              .join(" → "),
        ),
      ]);
    }
    const picker = document.createElement("select");
    picker.setAttribute("aria-label", "Visit");
    visits.forEach((v, j) =>
      picker.add(
        new Option("Cycle " + v.cycle + (v.flagged ? " · flagged" : ""), j),
      ),
    );
    picker.selectedIndex = Math.max(
      0,
      visits.findIndex((v) => v.cycle === cycle),
    );
    $("panel").append(" ", picker);
    const pick = () => {
      const v = visits[picker.selectedIndex],
        r = v.residual,
        t = v.hours;
      cycle = v.cycle;
      chart.setAttribute(
        "aria-label",
        "Whitened residuals for cycle " +
          cycle +
          ". Use exposure control to read values.",
      );
      paint = (w, h, index) => {
        const limit = Math.max(2, Math.ceil(Math.max(...r.map(Math.abs)))),
          mid = h / 2 - 7;
        const y = (a) => mid - ((mid - 20) * a) / limit;
        const x = (j) => 40 + ((w - 59) * (t[j] - t[0])) / (t.at(-1) - t[0]);
        mark(chart, "rect", {
          x: 40,
          y: y(1),
          width: w - 58,
          height: y(-1) - y(1),
          fill: "var(--shade)",
        });
        for (const z of [-limit, 0, limit]) {
          line(
            chart,
            "M40 " + y(z) + "H" + (w - 18),
            z === 0 ? orange : "var(--line)",
          );
          label(32, y(z) + 4, z, "end");
        }
        for (const j of [0, Math.floor(t.length / 2), t.length - 1])
          label(
            x(j),
            h - 5,
            fmt(t[j], 2) + "h",
            j === 0 ? "start" : j === t.length - 1 ? "end" : "middle",
          );
        line(chart, "M" + x(index) + " 10V" + (h - 29), "var(--dim)", 1, "3 4");
        r.forEach((v, j) => point(x(j), y(v), j, index === j, Math.abs(v) > 3));
        put(
          "stamp",
          "Cycle " +
            cycle +
            " · " +
            fmt(t[index], 4) +
            " h · residual " +
            fmt(r[index], 3) +
            " · " +
            (v.flagged ? "predictive discrepancy" : "no flag"),
        );
      };
      start("Exposure", t.length, Math.floor(t.length / 2), reset);
    };
    picker.onchange = () => {
      reset = true;
      pick();
    };
    pick();
  };
  controls(
    d.fits.map(
      (f) =>
        (f.tau_min ? fmt(f.tau_min, 3) + " min" : "Independent") +
        " · " +
        fmt(f.fraction, 5),
    ),
    d.fits.findIndex(
      (f) => f.intervals && f.fraction === a.components[0].fraction,
    ),
  );
}

function score() {
  const total = d.overall,
    counts = total.counts;
  header(
    d.study,
    "Recovery and missed signals",
    d.method +
      " · " +
      d.cases.length +
      " targets · " +
      pct(d.level) +
      " submitted intervals",
    "Noise · geometry",
  );
  headline(
    "Overall exact recovery",
    (counts.exact || 0) + " / " + total.eligible,
    (counts.harmonic || 0) +
      " harmonic only · " +
      (counts.missed || 0) +
      " missed · " +
      (counts.ambiguous || 0) +
      " tied",
  );
  source(
    "Exact matches take priority before half and double periods. A signal and a candidate are each assigned at most once. Timing must stay within one quarter duration over the span. Equal optima remain ambiguous.",
    "Only exact matches with reported intervals enter conditional coverage. The joint recovery count uses all eligible truths for that parameter. Unknown truth and short spans are excluded.",
    "Frozen predictions " + d.submission_sha256,
    "Answers " + d.answers_sha256,
  );
  const groups = [total, ...d.strata];
  choose = (i, reset) => {
    const group = groups[i];
    const entries = d.cases.flatMap((c) =>
      c.signals
        .filter(
          (s) =>
            !i || (s.noise === group.noise && s.geometry === group.geometry),
        )
        .map((s) => ({ ...s, target: c.id })),
    );
    put(
      "note",
      (d.alerts.unmatched || 0) +
        " unmatched " +
        (d.alerts.unmatched === 1 ? "alert" : "alerts") +
        " across the submission.",
    );
    put("panel", "Signal outcomes");
    put("subtitle", "Selected group");
    put(
      "scale",
      "Each mark represents one truth entry. Select a mark or move through the signals.",
    );
    const categories = [
      "exact",
      "harmonic",
      "missed",
      "ambiguous",
      "uncertain",
      "short span",
    ];
    for (const k of categories) fact(cap(k), group.counts[k] || 0);
    put(
      "caution",
      group.eligible +
        " eligible signals. Uncertain truth and short spans stay outside this denominator.",
    );
    put(
      "status",
      "Interval coverage among recovered signals can hide missed injections.",
    );
    const metrics = Object.entries(group.parameters);
    explain(
      "Parameter errors",
      metrics.length
        ? metrics.map(
            ([k, p]) =>
              cap(k.replaceAll("_", " ")) +
              " · " +
              p.measured +
              " measured of " +
              p.truth +
              (p.measured
                ? " · bias " +
                  fmt(p.bias, 6) +
                  " · mean absolute error " +
                  fmt(p.mae, 6) +
                  " · covered " +
                  p.covered +
                  " / " +
                  p.measured
                : " · No coverage estimate") +
              " · recovered and covered " +
              p.covered +
              " / " +
              p.truth,
          )
        : ["No eligible parameters."],
      true,
    );
    explain(
      "Alert outcomes · full submission",
      d.cases.map(
        (c) =>
          c.id +
          " · " +
          (c.alerts.map((a) => a.id + " " + a.status).join(" / ") ||
            "No alerts"),
      ),
    );
    if (!entries.length) {
      put("scale", "No reference signals in this selection.");
      return;
    }
    const list = entries.sort(
      (a, b) => categories.indexOf(a.status) - categories.indexOf(b.status),
    );
    chart.setAttribute(
      "aria-label",
      "Signal outcome groups. Use the signal control to inspect the individual matches.",
    );
    paint = (w, h, index) => {
      let j = 0;
      categories.forEach((key, row) => {
        const y = ((row + 0.5) * h) / categories.length,
          n = group.counts[key] || 0;
        label(0, y + 4, cap(key));
        line(chart, "M86 " + y + "H" + (w - 34));
        label(w - 2, y + 4, n, "end");
        for (let k = 0; k < n; k++, j++)
          point(
            96 + ((w - 148) * k) / Math.max(1, group.eligible - 1, n - 1),
            y,
            j,
            j === index,
            key !== "exact",
          );
      });
      const s = list[index];
      put(
        "stamp",
        s.target +
          " / " +
          s.signal +
          " · " +
          s.status +
          (s.alert ? " → " + s.alert : "") +
          (s.kind && s.kind !== "exact" ? " · " + s.kind + " period" : ""),
      );
    };
    start("Signal", list.length, 0, reset);
  };
  controls([
    "All targets",
    ...d.strata.map((g) => g.noise + " · " + g.geometry),
  ]);
}
new ResizeObserver(draw).observe(chart);
if (d.mode === "fit") fit();
else if (d.mode === "score") score();
else replay();
