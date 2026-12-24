"use strict";
const $ = (id) => document.getElementById(id),
  put = (id, value) => ($(id).textContent = value);
const data = JSON.parse($("data").textContent),
  meta = data.metadata,
  cfg = data.settings;
const rows = data.rows.filter((r) => r.day !== null),
  end = rows.at(-1).day || 1;
const stages = {
  intact: "Intact",
  positive: "Positive mask",
  protected: "Protected",
};
const fmt = (n, places = 2) =>
  n == null
    ? "—"
    : n.toLocaleString("en-US", { maximumFractionDigits: places });
const events = [],
  flags = [];
for (const [i, r] of rows.entries()) {
  if (r.flag) flags.push(i);
  if (r.event && r.segment) {
    const previous = rows[events.at(-1)];
    if (!previous || r.day - previous.day > data.clock.duration / 24)
      events.push(i);
    else if (r.distance < previous.distance) events[events.length - 1] = i;
  }
}
const slider = $("sample"),
  stage = $("stage"),
  span = $("span");
slider.max = rows.length - 1;
for (const key of data.stages) stage.add(new Option(stages[key], key));
stage.value = data.stages.at(-1);
put("target", meta.target + " · " + meta.observation);
put("unit", meta.flux_column + " · " + meta.flux_unit);
put(
  "config",
  cfg.method +
    " · " +
    cfg.window_hours +
    " h window · " +
    data.segments +
    " segments · " +
    fmt(data.usable) +
    " usable samples",
);
put(
  "source",
  [
    meta.product,
    meta.release,
    meta.flux_column,
    "TDB days relative to JD " + meta.reference_jd,
    "Table SHA-256 " + data.source,
    "Gaps above " + cfg.gap_hours + " h start a segment.",
  ].join(" · "),
);
put(
  "clock",
  data.clock
    ? "Conditional clock · Epoch " +
        data.clock.epoch +
        " d · Period " +
        data.clock.period +
        " d · Duration " +
        data.clock.duration +
        " h. Loss is the negative median corrected flux in the predicted windows on common support."
    : "No predicted clock supplied.",
);
$("event").disabled = !events.length;
$("flag").disabled = !flags.length;
document.querySelector(".event").hidden = !data.clock;
$("guide").onclick = () => $("method").showModal();
$("close").onclick = () => $("method").close();
$("theme").onchange = () =>
  (document.documentElement.dataset.theme = $("theme").value);

function add(parent, tag, attrs, content = "") {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  el.textContent = content;
  parent.append(el);
  return el;
}
function scale(values, top, height) {
  let low = Infinity,
    high = -Infinity;
  for (const v of values)
    if (v != null) {
      low = Math.min(low, v);
      high = Math.max(high, v);
    }
  if (low === Infinity) {
    low = 0;
    high = 1;
  }
  if (low === high) {
    const pad = Math.abs(low) * 0.0001 || 1;
    low -= pad;
    high += pad;
  }
  return { low, high, y: (v) => top + (height * (high - v)) / (high - low) };
}
function navigate(svg, low, high, left, width) {
  svg.onclick = (e) => {
    const time =
      low +
      ((e.clientX - svg.getBoundingClientRect().left - left) / width) *
        (high - low);
    let best = 0;
    for (let i = 1; i < rows.length; i++)
      if (Math.abs(time - rows[i].day) < Math.abs(time - rows[best].day))
        best = i;
    show(best, true);
  };
}
const overview = $("overview"),
  tracks = $("tracks");
const raw = scale(
  rows.filter((r) => r.segment).map((r) => r.flux),
  6,
  40,
);
let lens, focus;
function context() {
  overview.replaceChildren();
  const w = overview.clientWidth;
  const x = (r) => (w * r.day) / end;
  add(overview, "path", {
    stroke: "var(--data)",
    opacity: 0.75,
    d: rows
      .filter((r) => r.segment)
      .map(
        (r) => "M" + x(r).toFixed(1) + " " + raw.y(r.flux).toFixed(1) + "v1.5",
      )
      .join(""),
  });
  lens = add(overview, "rect", {
    y: 1,
    height: 50,
    fill: "var(--accent)",
    "fill-opacity": 0.12,
    stroke: "var(--accent)",
  });
  navigate(overview, 0, end, 0, w);
}
function draw(current) {
  tracks.replaceChildren();
  const W = tracks.clientWidth,
    left = Math.min(W * 0.33, 96),
    width = W - left - 10;
  const extent = Math.min(end, (+span.value * cfg.window_hours) / 24 || end);
  const low = Math.max(0, Math.min(end - extent, focus - extent / 2)),
    high = low + extent;
  const x = (r) => left + (width * (r.day - low)) / extent;
  const visible = rows.filter((r) => r.day >= low && r.day <= high);
  const value = (r) => r.values[stage.value];
  lens.setAttribute("x", (overview.clientWidth * low) / end);
  lens.setAttribute(
    "width",
    Math.max(2, (overview.clientWidth * extent) / end),
  );
  navigate(tracks, low, high, left, width);
  let block = null;
  for (const r of visible) {
    if (!r.event) {
      block = null;
      continue;
    }
    if (!block || r.day - block.last > cfg.gap_hours / 24) {
      block = {
        first: x(r),
        el: add(tracks, "rect", {
          class: "shade",
          x: x(r),
          y: 12,
          height: 271,
        }),
      };
    }
    block.last = r.day;
    block.el.setAttribute("width", Math.max(1, x(r) - block.first));
  }
  const input = [],
    ppm = [0];
  for (const r of visible) {
    if (r.segment) input.push(r.flux);
    for (const v of Object.values(r.values))
      if (v) {
        input.push(v.baseline);
        ppm.push(v.ppm);
      }
  }
  for (const corrected of [false, true]) {
    const top = corrected ? 176 : 14;
    const axis = scale(corrected ? ppm : input, top, 105);
    const get = (r) => (corrected ? value(r)?.ppm : r.segment ? r.flux : null);
    for (const v of [axis.high, axis.low]) {
      const y = axis.y(v);
      add(tracks, "line", { class: "grid", x1: left, x2: W - 8, y1: y, y2: y });
      add(
        tracks,
        "text",
        { x: left - 6, y: y + 4, "text-anchor": "end" },
        Number(v.toPrecision(W < 450 ? 5 : 8)),
      );
    }
    if (corrected) {
      add(tracks, "text", { x: 0, y: 151 }, "Corrected · ppm");
      add(tracks, "line", {
        x1: left,
        x2: W - 8,
        y1: axis.y(0),
        y2: axis.y(0),
        stroke: "var(--border)",
      });
    }
    let line = "",
      points = "",
      marks = "",
      last = null;
    for (const r of visible) {
      const px = x(r).toFixed(2),
        v = get(r);
      if (v != null) {
        const py = axis.y(v).toFixed(2);
        points += "M" + px + " " + py + "h.1";
        if (r.flag) marks += "M" + px + " " + py + "m-4 0l4 -4 4 4 -4 4z";
      }
      if (!corrected && value(r)) {
        line +=
          (last === r.segment ? "L" : "M") +
          px +
          " " +
          axis.y(value(r).baseline).toFixed(2);
        last = r.segment;
      } else if (r.segment) last = null;
    }
    add(tracks, "path", {
      d: points,
      stroke: "var(--data)",
      "stroke-linecap": "round",
      "stroke-width": visible.length > 800 ? 1.7 : 3.7,
      opacity: 0.87,
    });
    if (line) add(tracks, "path", { class: "trace", d: line });
    add(tracks, "path", { d: marks, stroke: "var(--accent)", fill: "none" });
    if (get(current) != null)
      add(tracks, "circle", {
        class: "selection",
        cx: x(current),
        cy: axis.y(get(current)),
        r: 4,
      });
  }
  add(tracks, "line", {
    class: "cursor",
    x1: x(current),
    x2: x(current),
    y1: 3,
    y2: 291,
  });
  for (const [v, pos, align] of [
    [low, left, "start"],
    [high, W - 8, "end"],
  ])
    add(tracks, "text", { x: pos, y: 311, "text-anchor": align }, fmt(v, 5));
}
function show(index, center = false) {
  const r = rows[index],
    name = stage.value,
    v = r.values[name];
  if (center || Math.abs(focus - r.day) > (+span.value * cfg.window_hours) / 48)
    focus = r.day;
  slider.value = index;
  slider.setAttribute("aria-valuetext", r.time + " days, cadence " + r.cadence);
  $("earlier").disabled = !index;
  $("later").disabled = index === rows.length - 1;
  put(
    "axis",
    "Elapsed days from " + rows[0].time + " TDB · Diamonds mark flags",
  );
  put(
    "segment",
    r.segment ? "Segment " + r.segment + (r.edge ? " · Edge" : "") : "Excluded",
  );
  put("cadence", "Cadence " + r.cadence);
  put(
    "status",
    [
      r.flag,
      r.event ? "Predicted event" : "",
      r.manual_break ? "Manual break" : "",
      !r.segment
        ? "Quality flag or missing flux"
        : !v
          ? "Insufficient support"
          : "",
    ]
      .filter(Boolean)
      .join(" · ") || "Usable sample",
  );
  put("metric", data.clock ? "Predicted window loss" : "Flagged samples");
  put(
    "measure",
    data.clock ? fmt(data.loss_ppm[name], 1) + " ppm" : fmt(data.flagged),
  );
  put(
    "count",
    data.clock
      ? fmt(data.common) + " shared samples"
      : fmt(data.positive) + " positive candidates",
  );
  const info = $("details");
  info.replaceChildren();
  for (const [label, val] of [
    ["TDB offset (d)", r.time],
    ["Row · Quality", r.row + " · " + r.quality],
    ["Input", r.flux],
    ["Baseline", v?.baseline],
    ["Residual", v?.residual],
    ["Corrected (ppm)", fmt(v?.ppm, 4)],
    ["Omission (ppm)", fmt(r.omission_ppm, 4)],
  ]) {
    const item = document.createElement("div"),
      dt = document.createElement("dt"),
      dd = document.createElement("dd");
    dt.textContent = label;
    dd.textContent = val ?? "—";
    item.append(dt, dd);
    info.append(item);
  }
  put(
    "change",
    v && r.values.intact
      ? "Change from intact fit · " +
          fmt(v.ppm - r.values.intact.ppm, 4) +
          " ppm"
      : "No paired estimate",
  );
  put(
    "support",
    data.unsupported[name] +
      " unsupported · " +
      (data.rows.length - data.usable) +
      " excluded · " +
      (data.rows.length - rows.length) +
      " without time",
  );
  draw(r);
}
slider.oninput = () => show(+slider.value);
$("earlier").onclick = () => show(+slider.value - 1);
$("later").onclick = () => show(+slider.value + 1);
stage.onchange = () => show(+slider.value);
span.onchange = () => show(+slider.value, true);
for (const [id, list] of [
  ["event", events],
  ["flag", flags],
])
  $(id).onclick = () =>
    show(list.find((i) => i > +slider.value) ?? list[0], true);
context();
show(events[0] ?? flags[0] ?? Math.floor(rows.length / 2), true);
new ResizeObserver(() => {
  context();
  show(+slider.value);
}).observe(tracks);
