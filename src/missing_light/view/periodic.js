"use strict";
const $ = (id) => document.getElementById(id),
  put = (id, value) => ($(id).textContent = value);
const d = JSON.parse($("data").textContent),
  limits = d.limits,
  rows = d.rows,
  alts = d.alternatives;
const fmt = (n, p = 2) =>
  n == null ? "—" : n.toLocaleString("en-US", { maximumFractionDigits: p });
const pct = (n) => fmt(100 * n, 1) + "%";
const cap = (s) => s[0].toUpperCase() + s.slice(1);
function add(parent, tag, attrs, content = "") {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  el.textContent = content;
  parent.append(el);
  return el;
}
function para(id, txt) {
  const p = document.createElement("p");
  p.textContent = txt;
  $(id).append(p);
}
function path(el, points, color, width = 1, dash = "none") {
  if (points)
    add(el, "path", {
      d: points,
      fill: "none",
      stroke: color,
      "stroke-width": width,
      "stroke-dasharray": dash,
      "stroke-linecap": "round",
    });
}
function label(el, x, y, v, anchor = "start") {
  add(el, "text", { x, y, "text-anchor": anchor }, v);
}
const accent = "var(--accent)",
  ink = "var(--ink)",
  blue = "var(--data)",
  dim = "var(--dim)";
const cycleColors = () =>
  document.documentElement.dataset.theme === "mono"
    ? [ink]
    : document.documentElement.dataset.theme === "paper"
      ? ["#185274", "#694679", "#156253", "#88500a", "#3b4d9e"]
      : ["#9fd4f1", "#d1bef2", "#92dbc9", "#e6d697", "#b8c9ff"];
function frame(id, a, b, lo, hi, unit) {
  const el = $(id);
  el.replaceChildren();
  const left = Math.min(76, el.clientWidth * 0.24),
    right = el.clientWidth - 12,
    bottom = el.clientHeight - 31;
  const x = (v) => left + ((right - left) * (v - a)) / (b - a || 1),
    y = (v) => bottom - ((v - lo) * (bottom - 13)) / (hi - lo || 1);
  for (const level of [hi, (lo + hi) / 2, lo]) {
    path(
      el,
      "M" + left + " " + y(level) + "H" + right,
      "var(--line)",
      1,
      "3 4",
    );
    label(el, left - 6, y(level) + 4, Number(level.toPrecision(4)), "end");
  }
  label(el, left, bottom + 25, fmt(a, 5) + unit);
  label(el, right, bottom + 25, fmt(b, 5) + unit, "end");
  const value = (e) =>
    a +
    ((e.clientX - el.getBoundingClientRect().left - left) * (b - a)) /
      (right - left);
  return { el, x, y, left, right, bottom, value };
}
const titles = {
  leader: "Leading peak",
  half: "Half period",
  double: "Double period",
  residual: "Residual",
  peak: "Rival",
  proposed: "Supplied",
};
let selected = 0,
  index = null,
  eventIndex = 0,
  bin = 0;
const labelClock = (r) => titles[r.kind] + " · " + fmt(r.period, 7) + " d";
put(
  "target",
  d.target +
    " · " +
    d.sectors.length +
    (d.sectors.length === 1 ? " observing visit" : " observing visits"),
);
put(
  "limits",
  limits.periods.join("–") +
    " d · " +
    limits.hours.join(", ") +
    " h · " +
    limits.depth.map((n) => fmt(n)).join("–") +
    " ppm",
);
put("state", cap(d.status));
put(
  "meaning",
  {
    "sensitive null": "No threshold crossing within these conditional limits.",
    "insufficient coverage":
      "The observations cannot support a negative result.",
    "unresolved variability":
      (d.threshold_crossed ? "Threshold crossed. " : "Below threshold. ") +
      "Excess scatter or correlation limits interpretation.",
    "unresolved candidate":
      "A dip crossed the threshold. Its origin remains open.",
  }[d.status],
);
put(
  "coverage",
  fmt(d.grid.length) +
    " periods · " +
    fmt(d.phase_trials) +
    " phase tests · Cut " +
    fmt(limits.threshold),
);
put("origin", "Day zero · JD " + d.origin + " TDB");
put(
  "source",
  d.target +
    " · " +
    rows.length +
    " usable measurements · Specification SHA-256 " +
    d.specification,
);
for (const s of d.sectors)
  para(
    "sources",
    s.name +
      " · " +
      s.column +
      " · " +
      s.used +
      " usable · " +
      s.excluded +
      " excluded · " +
      s.exposure_s +
      " s · Table SHA-256 " +
      s.source,
  );
$("theme").onchange = () => {
  document.documentElement.dataset.theme = $("theme").value;
  draw();
};
for (const [id, panel] of [
  ["guide", "method"],
  ["aliases", "family"],
  ["openGrid", "grid"],
])
  $(id).onclick = () => $(panel).showModal();
put(
  "domain",
  limits.periods.join("–") +
    " days · " +
    limits.hours.join(", ") +
    " hours · " +
    limits.depth.map((n) => fmt(n)).join("–") +
    " ppm · Density " +
    limits.density.join("–") +
    " g/cm³ · Drift budget " +
    pct(limits.drift) +
    " of shortest guiding duration.",
);
put(
  "support",
  "Worst tested phase coverage " +
    pct(d.min_covered) +
    ". Sensitive " +
    pct(d.min_sensitive) +
    ". Minimum-depth response " +
    pct(d.min_responsive) +
    ". Scaled scatter / stated error " +
    fmt(d.scatter_ratio) +
    ". Adjacent residual correlation " +
    fmt(d.noise.lag_one) +
    " across " +
    fmt(d.noise.pairs) +
    " pairs. Absolute values ≥ 0.5 or scatter above twice the stated error flag variability.",
);
$("period").max = d.grid.length - 1;
function grid(i) {
  const r = d.grid[i];
  $("period").value = i;
  put("periodLabel", "Trial " + (i + 1) + " · " + fmt(r.period, 8) + " days");
  put(
    "drift",
    "Drift to next interval midpoint ≤ " +
      fmt(r.drift_hours * 60, 4) +
      " min · Circular guide " +
      r.guide_hours.map((v) => fmt(v)).join("–") +
      " h",
  );
  $("widths").replaceChildren();
  for (const w of r.widths)
    para(
      "widths",
      w.hours +
        " h · " +
        w.phases +
        " phases · " +
        w.covered +
        " covered · " +
        w.sensitive +
        " sensitive · " +
        w.responsive +
        " responsive · Best score " +
        fmt(w.peak?.score),
    );
  if (r.excluded_hours.length)
    para(
      "widths",
      "Excluded at or above a quarter of this orbit · " +
        r.excluded_hours.join(", ") +
        " h",
    );
}
$("period").oninput = () => grid(+$("period").value);
grid(0);
$("aliases").disabled = !d.family.clocks;
if (d.family.clocks) {
  put("diagnosis", cap(d.family.status));
  for (const c of d.family.clocks) {
    const p = c.parity;
    para(
      "clocks",
      c.ratio +
        " × · " +
        fmt(c.period, 7) +
        " d" +
        (c.within_grid ? "" : " · outside search range") +
        (c.fit
          ? " · Score " +
            fmt(c.fit.score) +
            " · " +
            fmt(c.fit.loss_ppm, 1) +
            " ppm"
          : " · Unsupported") +
        (p?.difference_sigma != null
          ? " · Even " +
            fmt(p.even_ppm, 1) +
            " vs odd " +
            fmt(p.odd_ppm, 1) +
            " ppm · Contrast " +
            fmt(p.difference_sigma) +
            " σ"
          : p
            ? " · " + p.status
            : ""),
    );
  }
  const r = d.family.residual;
  para(
    "clocks",
    r
      ? "After masking the leader · " +
          fmt(r.period, 7) +
          " d · Score " +
          fmt(r.score) +
          " · Relative drift " +
          fmt(r.relative_drift_hours) +
          " h"
      : "No supported residual trial near the ratio.",
  );
}
$("available").hidden = !alts.length;
$("noFit").hidden = !!alts.length;
for (const [i, r] of alts.entries())
  $("clock").add(new Option(labelClock(r), i));
function spectrum() {
  const top =
    d.grid.reduce((m, r) => Math.max(m, r.peak?.score ?? 0), limits.threshold) *
    1.1;
  const f = frame("spectrum", ...limits.periods, 0, top, " d");
  let line = "";
  let move = true;
  for (const r of d.grid) {
    if (!r.peak) {
      move = true;
      continue;
    }
    line +=
      (move ? "M" : "L") +
      f.x(r.period).toFixed(2) +
      " " +
      f.y(Math.max(0, r.peak.score)).toFixed(2);
    move = false;
  }
  path(f.el, line, blue, 1.35);
  path(
    f.el,
    "M" + f.left + " " + f.y(limits.threshold) + "H" + f.right,
    dim,
    1,
    "5 5",
  );
  const peaks = alts.filter((r) => ["leader", "peak"].includes(r.kind));
  for (const r of peaks)
    add(f.el, "circle", {
      cx: f.x(r.period),
      cy: f.y(r.score),
      r: 3,
      fill: ink,
    });
  const current = alts[selected];
  if (
    current &&
    current.period >= limits.periods[0] &&
    current.period <= limits.periods[1]
  ) {
    const x = f.x(current.period);
    path(f.el, "M" + x + " 5V" + f.bottom, accent, 2);
  }
  f.el.onclick = (e) => {
    if (!peaks.length) return;
    const p = f.value(e);
    change(
      alts.indexOf(
        peaks.reduce((a, b) =>
          Math.abs(p - a.period) < Math.abs(p - b.period) ? a : b,
        ),
      ),
    );
  };
}
function members() {
  const r = alts[selected],
    b = r.fold[$("span").value][bin];
  const el = $("member");
  el.replaceChildren();
  for (const i of b.indices) el.add(new Option("JD " + rows[i].jd, i));
  el.disabled = !b.indices.length;
  if (!b.indices.includes(index)) index = b.indices[0] ?? null;
  if (index != null) el.value = index;
  $("bin").value = bin;
  put(
    "binLabel",
    "Bin " +
      (bin + 1) +
      " · " +
      fmt(b.left, 5) +
      " to " +
      fmt(b.right, 5) +
      " phase",
  );
  put(
    "binStats",
    b.indices.length
      ? fmt(b.mean_ppm, 2) + " ± " + fmt(b.error_ppm, 2) + " ppm"
      : "No contributing samples",
  );
  put(
    "dominant",
    b.indices.length +
      " samples · " +
      b.cycles +
      " cycles" +
      (b.cycles ? " · Largest weight share " + pct(b.dominant_fraction) : ""),
  );
}
function showDate() {
  const row = rows[index];
  put(
    "date",
    row
      ? d.sectors[row.sector].name +
          " · Cadence " +
          row.cadence +
          " · Cycle " +
          alts[selected].fold.cycle[index] +
          " · " +
          fmt(row.ppm) +
          " ± " +
          fmt(row.sigma) +
          " ppm"
      : "",
  );
}
function chooseBin(i, follow = true) {
  const r = alts[selected],
    list = r.fold[$("span").value];
  bin = Math.max(0, Math.min(list.length - 1, i));
  members();
  if (follow && index != null) {
    const k = r.events.findIndex((e) => e.cycle === r.fold.cycle[index]);
    if (k >= 0) eventIndex = k;
  }
  draw();
}
function setSpan() {
  const bins = alts[selected].fold[$("span").value];
  $("bin").max = bins.length - 1;
  let i = bins.findIndex((b) => b.indices.includes(index));
  if (i < 0)
    i = bins.reduce(
      (a, b, j) =>
        b.indices.length &&
        (!bins[a].indices.length ||
          Math.abs(j - bins.length / 2) < Math.abs(a - bins.length / 2))
          ? j
          : a,
      0,
    );
  chooseBin(i);
}
function change(i) {
  selected = i;
  $("clock").value = i;
  const r = alts[i],
    el = $("event");
  el.replaceChildren();
  put(
    "estimate",
    fmt(r.hours, 3) +
      " h · " +
      fmt(r.loss_ppm, 1) +
      " ± " +
      fmt(r.error_ppm, 1) +
      " ppm · Score " +
      fmt(r.score) +
      (r.masked.length ? " · " + r.masked.length + " masked" : ""),
  );
  for (const [j, e] of r.events.entries())
    el.add(
      new Option(
        e.cycle + " · " + e.status + (e.sensitive ? " · sensitive" : ""),
        j,
      ),
    );
  el.disabled = !r.events.length;
  $("miss").disabled = !r.events.some((e) => e.status === "missed");
  eventIndex = Math.max(
    0,
    r.events.findIndex((e) =>
      index == null ? e.indices.length : e.cycle === r.fold.cycle[index],
    ),
  );
  $("sectors").replaceChildren();
  for (const v of r.sectors)
    para(
      "sectors",
      v.name +
        " · " +
        v.full +
        " full, " +
        v.partial +
        " partial, " +
        v.missed +
        " missed · " +
        v.sensitive +
        " sensitive · " +
        v.samples +
        " overlapping exposures",
    );
  if (
    index != null &&
    !r.masked.includes(index) &&
    !r.fold[$("span").value].some((b) => b.indices.includes(index))
  )
    $("span").value = "orbit";
  setSpan();
}
$("clock").onchange = () => change(+$("clock").value);
function followEvent() {
  const e = alts[selected].events[eventIndex];
  if (!e?.indices.length) {
    draw();
    return;
  }
  index = e.indices.reduce((i, j) =>
    Math.abs(rows[i].day - e.center) < Math.abs(rows[j].day - e.center) ? i : j,
  );
  if (
    !alts[selected].fold[$("span").value].some((b) => b.indices.includes(index))
  )
    $("span").value = "orbit";
  setSpan();
}
$("event").onchange = () => {
  eventIndex = +$("event").value;
  followEvent();
};
$("miss").onclick = () => {
  const list = alts[selected].events;
  let j = list.findIndex((e, i) => i > eventIndex && e.status === "missed");
  eventIndex = j < 0 ? list.findIndex((e) => e.status === "missed") : j;
  draw();
};
$("bin").oninput = () => chooseBin(+$("bin").value);
$("span").onchange = setSpan;
$("member").onchange = () => {
  index = +$("member").value;
  chooseBin(bin);
};
function contacts(r) {
  const e = r.events[eventIndex],
    el = $("contacts");
  el.replaceChildren();
  if (!e) {
    put("center", "No predicted contact in the span");
    put("eventText", "");
    return;
  }
  $("event").value = eventIndex;
  put("center", "JD " + Number(e.jd).toFixed(8) + " TDB");
  const w = el.clientWidth - 2;
  add(el, "rect", {
    x: 1,
    y: 6,
    width: w,
    height: 16,
    fill: "var(--base)",
    stroke: dim,
  });
  for (const [list, color, y, h] of [
    [e.sampled_hours, blue, 7, 14],
    [e.single_sensitive_hours, accent, 24, 3],
  ])
    for (const [a, b] of list)
      add(el, "rect", {
        x: 1 + w * (a / r.hours + 0.5),
        y,
        width: (w * (b - a)) / r.hours,
        height: h,
        fill: color,
      });
  label(el, 0, 45, "−" + fmt(r.hours / 2, 4) + " h");
  label(el, w, 45, "+" + fmt(r.hours / 2, 4) + " h", "end");
  put(
    "eventText",
    pct(e.fraction) +
      " sampled · " +
      e.indices.length +
      " overlapping · " +
      e.in_box.length +
      " midpoints · Loss " +
      fmt(e.loss_ppm, 1) +
      " ppm · Sensitivity limit " +
      fmt(e.limit_ppm, 1) +
      " ppm",
  );
}
function draw() {
  spectrum();
  if (!alts.length) return;
  const r = alts[selected],
    mode = $("span").value,
    groups = r.fold[mode],
    b = groups[bin];
  const marked = new Set(b.indices),
    masked = new Set(r.masked);
  const span = d.span || 1;
  let low = -1,
    high = 1;
  for (const row of rows) {
    low = Math.min(low, row.ppm);
    high = Math.max(high, row.ppm);
  }
  if (r.loss_ppm != null) {
    low = Math.min(low, r.baseline_ppm - r.loss_ppm);
    high = Math.max(high, r.baseline_ppm);
  }
  const timeline = frame("timeline", 0, span, low, high, " d");
  const folded = frame(
    "fold",
    groups[0].left,
    groups.at(-1).right,
    low,
    high,
    "",
  );
  const f = folded;
  add(f.el, "rect", {
    x: f.x(b.left),
    y: 6,
    width: f.x(b.right) - f.x(b.left),
    height: f.bottom - 6,
    fill: accent,
    opacity: 0.22,
  });
  const palette = cycleColors();
  const tracks = palette.map(() => "");
  let points = "",
    markers = "",
    hidden = "";
  for (const [j, e] of r.events.entries()) {
    const x = timeline.x(Math.min(span, Math.max(0, e.center)));
    const color = j === eventIndex ? accent : dim;
    const a = timeline.x(Math.max(0, e.start)),
      z = timeline.x(Math.min(e.stop, span));
    add(timeline.el, "rect", {
      x: a,
      y: 14,
      width: Math.max(z - a, 1),
      height: timeline.bottom - 14,
      fill: color,
      opacity: j === eventIndex ? 0.24 : 0.08,
    });
    if (e.status === "missed")
      path(timeline.el, "M" + (x - 3) + " 5l6 6m-6 0l6 -6", color, 1.6);
    else
      add(timeline.el, "circle", {
        cx: x,
        cy: 8,
        r: 3,
        stroke: color,
        fill: e.status === "full" ? color : "none",
      });
  }
  for (const [i, row] of rows.entries()) {
    const x = timeline.x(row.day),
      y = timeline.y(row.ppm);
    const point = "M" + x.toFixed(2) + " " + y.toFixed(2);
    if (masked.has(i)) {
      hidden += point + "h.1";
      continue;
    }
    points += point + "h.1";
    if (marked.has(i)) markers += point + "m-3 0l3 -3 3 3 -3 3z";
    const phase = r.fold.phase[i];
    if (phase >= groups[0].left && phase < groups.at(-1).right)
      tracks[Math.abs(r.fold.cycle[i]) % palette.length] +=
        "M" + f.x(phase).toFixed(2) + " " + f.y(row.ppm).toFixed(2) + "h.1";
  }
  path(timeline.el, hidden, "var(--border)", 1);
  path(timeline.el, points, blue, rows.length > 4000 ? 1.15 : 2.1);
  path(timeline.el, markers, accent, 1.5);
  for (const [i, track] of tracks.entries())
    path(f.el, track, palette[i], mode === "orbit" ? 1.6 : 2.7);
  for (const g of groups)
    if (g.indices.length)
      path(
        f.el,
        "M" + f.x(g.left) + " " + f.y(g.mean_ppm) + "H" + f.x(g.right),
        ink,
        2.5,
      );
  if (r.loss_ppm != null) {
    const edge = r.hours / 48 / r.period;
    path(
      f.el,
      "M" +
        f.left +
        " " +
        f.y(r.baseline_ppm) +
        "H" +
        f.x(-edge) +
        "V" +
        f.y(r.baseline_ppm - r.loss_ppm) +
        "H" +
        f.x(edge) +
        "V" +
        f.y(r.baseline_ppm) +
        "H" +
        f.right,
      accent,
      1.8,
      "5 4",
    );
  }
  if (index != null)
    for (const [panel, pos] of [
      [timeline, rows[index].day],
      [f, r.fold.phase[index]],
    ])
      add(panel.el, "circle", {
        cx: panel.x(pos),
        cy: panel.y(rows[index].ppm),
        r: 5,
        fill: "none",
        stroke: accent,
        "stroke-width": 2,
      });
  f.el.onclick = (e) =>
    chooseBin(Math.floor((f.value(e) - groups[0].left) / (b.right - b.left)));
  timeline.el.onclick = (e) => {
    if (!r.events.length) return;
    const day = timeline.value(e);
    eventIndex = r.events.reduce(
      (a, v, i) =>
        Math.abs(v.center - day) < Math.abs(r.events[a].center - day) ? i : a,
      0,
    );
    followEvent();
  };
  contacts(r);
  showDate();
}
if (alts.length) change(0);
else draw();
new ResizeObserver(draw).observe($("spectrum"));
