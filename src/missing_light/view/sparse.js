"use strict";
const $ = (id) => document.getElementById(id),
  put = (id, v) => ($(id).textContent = v);
const d = JSON.parse($("data").textContent),
  rows = d.rows,
  family = d.aliases,
  timing = d.timing;
const fmt = (n, p = 2) =>
  n == null ? "—" : n.toLocaleString("en-US", { maximumFractionDigits: p });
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
function label(svg, x, y, v, anchor = "start") {
  mark(svg, "text", { x, y, "text-anchor": anchor }, v);
}
function panel(trigger, id) {
  const dialog = $(id);
  const heading = dialog.querySelector("h2");
  heading.tabIndex = -1;
  $(trigger).onclick = () => {
    dialog.showModal();
    heading.focus({ preventScroll: true });
    dialog.scrollTop = 0;
  };
  dialog.querySelector("button").onclick = () => dialog.close();
}
$("theme").onchange = (e) =>
  (document.documentElement.dataset.theme = e.target.value);
panel("guide", "method");

const amber = "var(--accent)",
  blue = "var(--data)",
  ink = "var(--ink)",
  muted = "var(--dim)";
const date = (v) => Number(v).toFixed(7);
const count = (v, what) => fmt(v) + " " + what + (v === 1 ? "" : "s");
const option = (id, text, value) => $(id).add(new Option(text, String(value)));
put("target", d.target);
put(
  "domain",
  `${fmt(rows.length)} exposures · ${count(d.segments.length, "segment")} · ${fmt(d.span, 4)} days`,
);
put("measure", cap(d.status));
put(
  "counts",
  `${count(d.events.length, "peak")} · ${fmt(d.valid_trials)} supported fits · score cut ${d.limits.threshold}`,
);
put(
  "limits",
  `${d.limits.hours.join(", ")} h · ${d.limits.periods.join("–")} d · ${fmt(d.trials)} trials · ${fmt(d.crossings)} crossings. Specification ${d.specification}`,
);
for (const s of d.sectors)
  append(
    "details",
    "p",
    `${s.name} · ${s.column} · ${s.exposure_s} s · ${s.used} used · ${s.excluded} excluded · ${s.source}`,
  );
function plot(id, height) {
  const svg = $(id);
  svg.replaceChildren();
  if (height) svg.style.height = height + "px";
  const w = svg.clientWidth,
    h = svg.clientHeight;
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
  return { svg, w, h };
}
function dot(svg, cx, cy, r, fill, stroke = fill) {
  mark(svg, "circle", { cx, cy, r, fill, stroke, "stroke-width": 1.6 });
}
function fact(term, value) {
  const row = append("fits", "div", "");
  for (const [tag, v] of [
    ["dt", term],
    ["dd", value],
  ]) {
    const item = document.createElement(tag);
    item.textContent = v;
    row.append(item);
  }
}
function nearest(values, pos) {
  let k = 0;
  values.forEach((v, i) => {
    if (Math.abs(v - pos) < Math.abs(values[k] - pos)) k = i;
  });
  return k;
}
function local() {
  const e = d.events[$("event").selectedIndex],
    cursor = $("cursor");
  const points = rows.slice(e.segment_start, e.segment_start + e.model.length);
  const { svg, w, h } = plot("chart");
  const left = points[0].day,
    right = points.at(-1).day;
  const x = (day) => 58 + ((day - left) / (right - left)) * (w - 72);
  const values = points.map((v) => v.ppm).concat(e.model, e.baseline);
  const hi = Math.max(...values),
    lo = Math.min(...values);
  const y = (v) => 19 + ((hi - v) / (hi - lo || 1)) * (h - 61);
  const span = (right - left) * 24;
  for (let j = 0; j <= 4; j++) {
    const v = lo + ((hi - lo) * j) / 4;
    line(svg, `M58 ${y(v)}H${w - 14}`);
    label(
      svg,
      51,
      y(v) + 4,
      Math.abs(v) > 99999 ? v.toExponential(0) : fmt(v, 0),
      "end",
    );
  }
  for (let j = 0; j <= (w > 480 ? 4 : 2); j++) {
    const day = left + ((right - left) * j) / (w > 480 ? 4 : 2);
    label(
      svg,
      x(day),
      h - 18,
      fmt((day - left) * 24, span < 1 ? 3 : 2) + (j === 0 ? " h" : ""),
      j === (w > 480 ? 4 : 2) ? "end" : "middle",
    );
  }
  const times = points.map((v) => x(v.day));
  const trace = (arr) =>
    arr.map((v, i) => (i ? "L" : "M") + times[i] + " " + y(v)).join("");
  line(svg, trace(e.baseline), muted, 1.5, "5 4");
  line(svg, trace(e.model), amber, 2.1);
  points.forEach((r, i) =>
    dot(svg, times[i], y(r.ppm), points.length > 200 ? 1 : 1.9, blue),
  );
  const marker = mark(svg, "g", {});
  function selectPoint() {
    marker.replaceChildren();
    const idx = Number(cursor.value),
      p = points[idx];
    line(marker, `M${times[idx]} 10V${h - 36}`, amber, 1, "3 4");
    dot(marker, times[idx], y(p.ppm), 6, "none", amber);
    const desc = `JD ${p.jd} · Cadence ${p.cadence} · ${fmt(p.ppm, 1)} ± ${fmt(p.sigma, 1)} ppm`;
    put("stamp", desc);
    cursor.setAttribute("aria-valuetext", desc);
  }
  cursor.oninput = selectPoint;
  selectPoint();
  svg.onclick = (event) => {
    cursor.value = nearest(
      times,
      event.clientX - svg.getBoundingClientRect().left,
    );
    selectPoint();
  };
}
function showEvent() {
  const e = d.events[$("event").selectedIndex],
    a = e.alternative,
    b = e.bounds;
  put("verdict", cap(e.status));
  put(
    "epoch",
    e.partial
      ? "Midpoint unknown"
      : `JD ${date(e.jd)}` +
          (e.sigma_days == null ? "" : ` ± ${fmt(e.sigma_days * 1440)} min`),
  );
  $("fits").replaceChildren();
  fact("Trial duration", fmt(24 * e.width) + " h");
  fact("Fit depth", `${fmt(e.depth_ppm, 0)} ± ${fmt(e.error_ppm, 0)} ppm`);
  fact("Before / in / after", [e.left, e.inside, e.right].join(" / "));
  fact("Score", fmt(e.score));
  fact("Δχ² vs " + a.kind, fmt(a.delta_chi2, 1));
  fact("Lag · local / visit", fmt(e.lag_one) + " / " + fmt(e.visit_lag_one));
  put(
    "extent",
    b.indices
      ? `Peak loss ≥ ${fmt(Math.floor(b.min_depth_ppm), 0)} ppm and visible span ≥ ${fmt(Math.floor(b.min_hours * 100) / 100)} h, assuming a linear baseline and a single event.`
      : "No supported lower bound on the visible loss.",
  );
  const cursor = $("cursor");
  cursor.max = e.model.length - 1;
  cursor.value = nearest(
    rows
      .slice(e.segment_start, e.segment_start + e.model.length)
      .map((v) => v.day),
    e.center,
  );
  local();
}
if (d.events.length) {
  $("local").hidden = false;
  d.events.forEach((e, i) => option("event", `${e.id} · ${cap(e.status)}`, i));
  const supported = d.events.filter((e) => e.status === "isolated candidate");
  const events = supported.length ? supported : d.events;
  $("event").value =
    events.reduce((a, b) => (a.score >= b.score ? a : b)).id - 1;
  $("event").onchange = showEvent;

  showEvent();
}

function lanes() {
  const modes = family.modes,
    selected = $("mode").selectedIndex,
    m = modes[selected];
  const { svg, w, h } = plot("lanes", modes.length * 46 + 43);
  const end = Math.max(
    ...modes.flatMap((v) => v.future.map((f) => f.day + f.half_days)),
  );
  const x = (t) => 74 + (t / end) * (w - 90);
  const edge = x(d.span);
  mark(svg, "rect", {
    x: edge,
    y: 0,
    width: w - edge,
    height: h - 32,
    fill: "var(--plane)",
  });
  const guide = `M${edge} 0V${h - 32}`;
  line(svg, guide, muted, 1, "2 4");
  const ticks = w > 500 ? 5 : 2;
  for (let j = 0; j <= ticks; j++)
    label(
      svg,
      x((end * j) / ticks),
      h - 9,
      fmt((end * j) / ticks, 1),
      j === ticks ? "end" : "middle",
    );
  // Display spans that share a pixel together. Tests always use native dates.
  const coverage = [];
  for (const [l, r] of d.segments) {
    const a = x(rows[l].day),
      b = Math.max(x(rows[r - 1].day), a + 1);
    const last = coverage.at(-1);
    if (last && last[1] >= a) last[1] = Math.max(last[1], b);
    else coverage.push([a, b]);
  }
  modes.forEach((v, i) => {
    const y = i * 46 + 22;
    if (i === selected) line(svg, `M2 ${y - 14}v28`, amber, 3);
    label(
      svg,
      10,
      y + 4,
      fmt(v.period_days, v.period_days >= 100 ? 1 : 2) + " d",
    );
    line(svg, `M74 ${y}H${w - 16}`);
    line(
      svg,
      coverage.map(([a, b]) => `M${a} ${y}H${b}`).join(""),
      "var(--border)",
      5,
    );
    for (const id of family.anchors)
      dot(svg, x(d.events[id - 1].center), y, 4, blue);
    for (const r of v.past) {
      const t = x(r.day);
      dot(svg, t, y, 6, "var(--surface)");
      if (r.status === "gap") dot(svg, t, y, 4, "var(--surface)", muted);
      else if (r.status === "sensitive absence")
        line(svg, `M${t - 5} ${y - 5}l10 10m0 -10l-10 10`, amber, 2.5);
      else if (r.status === "dip present")
        line(svg, `M${t - 6} ${y}h12m-6 -6v12`, ink, 2.5);
      else label(svg, t, y + 4, "?", "middle");
    }
    for (const r of v.future) {
      const t = x(r.day);
      line(
        svg,
        `M${x(r.day - r.half_days)} ${y}H${x(r.day + r.half_days)}`,
        amber,
        3,
      );
      line(
        svg,
        `M${t} ${y - 6}l6 6 -6 6 -6 -6Z`,
        v.status === "retained" ? amber : muted,
        1.7,
      );
    }
  });
  svg.onclick = (ev) => {
    const i = Math.floor((ev.clientY - svg.getBoundingClientRect().top) / 46);
    if (modes[i]) {
      $("mode").value = i;
      lanes();
    }
  };
  const scroller = svg.parentElement;
  if (
    selected * 46 < scroller.scrollTop ||
    (selected + 1) * 46 > scroller.scrollTop + scroller.clientHeight
  )
    scroller.scrollTop = Math.max(0, selected * 46 - 92);
  const [lo, hi] = m.interval_days;
  const lines = [
    `${cap(m.status)} · ${count(m.cycles, "cycle")} · ${lo.toFixed(6)}–${hi.toFixed(6)} d`,
  ];
  for (const r of m.past)
    lines.push(
      `JD ${date(r.jd)} · ${r.status}` +
        (r.tests.length
          ? ` · ${r.tests.length}/17 offsets · peak score ${fmt(Math.max(...r.tests.map((t) => t.score)))}`
          : ""),
    );
  if (!m.past.length)
    lines.push("No other centre predicted during the observation span.");
  put("summary", lines.join("\n"));
  $("summary").scrollTop = 0;
  $("future").replaceChildren();
  put(
    "forecast",
    m.status === "challenged"
      ? "Challenged period · hypothetical only"
      : "Conditional on a constant period",
  );
  for (const f of m.future)
    append(
      "future",
      "li",
      `${date(f.start)} – ${date(f.end)}${f.ambiguous ? " · overlap" : ""}`,
    );
}
put("connection", cap(family.status));
if (family.modes.length) {
  $("family").hidden = $("choose").hidden = false;
  put(
    "connection",
    `Events ${family.anchors.join(" and ")} · ${count(family.modes.length, "period")} tested at ${fmt(family.tested_depth_ppm, 0)} ppm and ${fmt(family.tested_hours)} h`,
  );
  put("axis", `Days from JD ${d.origin} · Shaded region beyond observations`);
  family.modes.forEach((v, i) =>
    option("mode", `${v.period_days.toFixed(6)} d · ${v.status}`, i),
  );
  $("mode").selectedIndex = Math.max(
    0,
    family.modes.findIndex((m) => m.status === "retained"),
  );
  $("mode").onchange = lanes;
  lanes();
}
function trajectory() {
  const { svg, w, h } = plot("path");
  const index = $("cycle").selectedIndex;
  const full = timing.cycles.concat(timing.gaps).map((r) => r.cycle);
  const low = Math.min(...full),
    high = Math.max(...full);
  const x = (k) => 58 + ((k - low) / (high - low)) * (w - 90);
  const y = (t) => 18 + ((1 - t / timing.minutes) * (h - 56)) / 2;
  for (const t of [-timing.minutes, 0, timing.minutes]) {
    line(svg, `M48 ${y(t)}H${w - 16}`);
    label(svg, 44, y(t) + 4, fmt(t, 1), "end");
  }
  const step = Math.ceil(
    (high - low + 1) / Math.max(2, Math.floor((w - 48) / 44)),
  );
  for (let k = low; k <= high; k += step) label(svg, x(k), h - 10, k, "middle");
  for (const r of timing.gaps) label(svg, x(r.cycle), y(0) + 4, "×", "middle");
  const a = timing.cycles;
  a.forEach((r, i) => {
    const t = x(r.cycle),
      last = a[i - 1];
    if (last && last.cycle === r.cycle - 1) {
      line(
        svg,
        `M${x(last.cycle)} ${y(last.linear_min)}L${t} ${y(r.linear_min)}`,
        muted,
        2,
        "4 3",
      );
      line(
        svg,
        `M${x(last.cycle)} ${y(last.offset_min)}L${t} ${y(r.offset_min)}`,
        blue,
        1.8,
      );
    }
    line(
      svg,
      `M${t} ${y(r.profile_minutes[0])}V${y(r.profile_minutes[1])}`,
      blue,
      3,
    );
    dot(svg, t, y(r.linear_min), 2, "var(--surface)", muted);
    dot(svg, t, y(r.offset_min), 3, blue);
    if (i === index) dot(svg, t, y(r.offset_min), 7, "none", amber);
  });
  const r = a[index];
  put(
    "offset",
    `JD ${date(r.jd)} · ${fmt(r.offset_min)} min${r.at_limit ? " (at limit)" : ""} · Linear ${fmt(r.linear_min)} min · Local range ${r.profile_minutes.map((v) => fmt(v)).join(" to ")} min`,
  );
  svg.onclick = (ev) => {
    $("cycle").value = nearest(
      a.map((v) => x(v.cycle)),
      ev.clientX - svg.getBoundingClientRect().left,
    );
    trajectory();
  };
}
if (timing) {
  $("timing").hidden = $("aboutTiming").hidden = false;
  put(
    "clock",
    `JD ${timing.epoch} · ${timing.period_days} d · ${timing.hours} h · ±${timing.minutes} min · ${timing.used} usable · ${timing.gaps.length} skipped`,
  );
  put("decision", cap(timing.status));
  if (timing.cycles) {
    $("compare").hidden = false;
    timing.cycles.forEach((v, i) => option("cycle", v.cycle, i));
    $("cycle").onchange = trajectory;
    trajectory();
    put(
      "gain",
      `Linear ${fmt(timing.regular_score)} → flexible ${fmt(timing.flexible_score)} · gain ${fmt(timing.gain)}`,
    );
    for (const [name, c] of Object.entries(timing.controls)) {
      append(
        "controls",
        "h3",
        name === "white" ? "Independent noise" : "Resampled blocks",
      );
      append(
        "controls",
        "p",
        `${c.regular_alerts} → ${c.flexible_alerts} alerts in ${c.trials} trials (+${c.additional_alerts}). Tail fractions for score, gain and gain over a regular train · ${[c.flexible_p, c.gain_p, c.regular_train_p].map((v) => fmt(v, 4)).join(" / ")}`,
      ).className = "meta";
    }
    put(
      "lag",
      `Off-event lag ${fmt(timing.lag_one)} · Seed ${timing.seed}` +
        (timing.raw_candidate && timing.status !== "timing candidate"
          ? " · Promotion withheld after noise check"
          : ""),
    );
  }
}
let lastWidth;
new ResizeObserver(([entry]) => {
  if (lastWidth === entry.contentRect.width) return;
  lastWidth = entry.contentRect.width;
  if (d.events.length) local();
  if (family.modes.length) lanes();
  if (timing?.cycles) trajectory();
}).observe(document.querySelector("main"));
