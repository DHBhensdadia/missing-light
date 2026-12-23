"use strict";
const $ = (id) => document.getElementById(id),
  set = (id, value) => ($(id).textContent = value);
const d = JSON.parse($("data").textContent),
  { events, identity, corrections } = d;
const layers = ["both", "sap", "pdc"];
const number = (x, digits = 2) =>
  x == null
    ? "—"
    : x.toLocaleString("en-US", {
        maximumFractionDigits: digits,
        minimumFractionDigits: digits,
      });
const ppm = (v) => (v == null ? "Unavailable" : number(v) + " ppm");
const nearest = (e) =>
  e.rows.reduce((best, r, j) => {
    if (best < 0) return j;
    const prior = e.rows[best];
    if ((r.sap_ppm == null) !== (prior.sap_ppm == null))
      return r.sap_ppm == null ? best : j;
    return Math.abs(+r.hours) < Math.abs(+prior.hours) ? j : best;
  }, -1);
const positions = events.map(nearest);
let current = 0,
  layer = "both",
  marks = [];
let low = 0,
  high = 0;
for (const e of events)
  if (e.state !== "unsupported")
    for (const r of e.rows) {
      if (r.sap_ppm != null && r.pdc_ppm != null) {
        low = Math.min(low, r.sap_ppm, r.pdc_ppm);
        high = Math.max(high, r.sap_ppm, r.pdc_ppm);
      }
    }
function draw() {
  const chart = $("curve"),
    ctx = chart.getContext("2d"),
    s = getComputedStyle(document.documentElement);
  const e = events[current],
    selected = positions[current];
  const w = chart.clientWidth,
    h = chart.clientHeight,
    k = Math.min(3, devicePixelRatio || 1);
  chart.width = Math.round(w * k);
  chart.height = Math.round(h * k);
  ctx.scale(k, k);
  const color = (key) => s.getPropertyValue("--" + key).trim();
  const line = (x, y, u, v, key = "line") => {
    ctx.strokeStyle = color(key);
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(u, v);
    ctx.stroke();
  };
  const a = Math.min(82, w * 0.29),
    b = w - 10,
    top = 20,
    base = h - 52,
    rail = h - 34;
  const X = (t) => a + (b - a) * (0.5 + t / 4);
  const scale = Number.isFinite(high - low)
    ? 1
    : Math.max(Math.abs(high), Math.abs(low));
  const Y = (v) =>
    high === low
      ? (top + base) / 2
      : base -
        ((v / scale - low / scale) / (high / scale - low / scale)) *
          (base - top);
  ctx.font = "13px ui-monospace,monospace";
  ctx.fillStyle = color("shade");
  ctx.fillRect(X(-0.3), top, X(0.3) - X(-0.3), base - top);
  ctx.fillStyle = color("dim");
  ctx.textAlign = "right";
  for (const v of new Set([low, high, 0])) {
    if (
      v === 0 &&
      high > 0 &&
      low < 0 &&
      Math.min(Y(v) - top, base - Y(v)) < 16
    )
      continue;
    line(a, Y(v), b, Y(v), v === 0 ? "border" : "line");
    ctx.fillText(String(+v.toPrecision(5)), a - 7, Y(v) + 4, a - 9);
  }
  ctx.textAlign = "center";
  for (const t of [-2, 0, 2]) {
    const label = String(+(t * d.duration).toPrecision(5));
    ctx.textAlign = t < 0 ? "left" : t > 0 ? "right" : "center";
    ctx.fillText(label, X(t), h - 6, (b - a) * 0.42);
  }
  marks = [];
  const supported = e.state !== "unsupported";
  if (selected >= 0)
    line(
      X(e.rows[selected].offset),
      top,
      X(e.rows[selected].offset),
      rail,
      "ink",
    );
  const render = (r, i) => {
    const x = X(r.offset);
    const point = (y, sap) => {
      const key = sap ? "data" : "accent";
      marks.push([x, y, i]);
      if (i === selected) {
        ctx.beginPath();
        ctx.arc(x, y, 6, 0, Math.PI * 2);
        ctx.strokeStyle = color("surface");
        ctx.lineWidth = 5;
        ctx.stroke();
        ctx.strokeStyle = color("ink");
        ctx.lineWidth = 1.7;
        ctx.stroke();
        ctx.lineWidth = 1;
      }
      if (sap) {
        ctx.beginPath();
        ctx.arc(x, y, 2.25, 0, Math.PI * 2);
        ctx.fillStyle = color(key);
        ctx.fill();
      } else {
        ctx.lineWidth = 1.6;
        line(x - 3, y, x + 3, y, key);
        line(x, y - 3, x, y + 3, key);
        ctx.lineWidth = 1;
      }
    };
    if (r.quality !== "0" || r.sap == null || r.pdc == null) {
      line(x, rail - 3, x, rail + 3, "dim");
      marks.push([x, rail, i]);
      if (i === selected) point(rail, true);
    } else if (supported) {
      if (layer !== "pdc") point(Y(r.sap_ppm), true);
      if (layer !== "sap") point(Y(r.pdc_ppm), false);
    } else marks.push([x, rail, i]);
  };
  e.rows.forEach((r, i) => {
    if (i !== selected) render(r, i);
  });
  if (selected >= 0) render(e.rows[selected], selected);
}
function sample(index) {
  const rows = events[current].rows;
  positions[current] = index;
  const r = rows[index];
  $("samples").max = Math.max(0, rows.length - 1);
  $("samples").value = Math.max(0, index);
  $("samples").disabled = rows.length < 2;
  $("back").disabled = index <= 0;
  $("forward").disabled = index >= rows.length - 1;
  set("identity", r ? "Cadence " + r.cadence : "No timed exposure");
  set("time", r ? r.time + " BTJD" : "");
  const state = r
    ? [
        r.quality !== "0" ? "Flag " + r.quality : "",
        r.sap == null ? "Missing SAP" : "",
        r.pdc == null ? "Missing PDCSAP" : "",
      ]
        .filter(Boolean)
        .join(" · ")
    : "";
  set(
    "point",
    r
      ? "SAP " + (r.sap ?? "—") + "  /  PDCSAP " + (r.pdc ?? "—") + " " + d.unit
      : "",
  );
  set(
    "quality",
    r
      ? "Row " +
          r.row +
          " · " +
          (state ||
            { pre: "Before", center: "Centre", post: "After" }[r.band] ||
            "Outside bands") +
          " · Relative ppm " +
          number(r.sap_ppm) +
          " / " +
          number(r.pdc_ppm)
      : "",
  );
  $("samples").setAttribute(
    "aria-valuetext",
    $("identity").textContent +
      " " +
      $("point").textContent +
      " " +
      $("quality").textContent,
  );
  draw();
}
function measure(label, value) {
  const item = document.createElement("div"),
    term = document.createElement("dt"),
    desc = document.createElement("dd");
  term.textContent = label;
  desc.textContent = value;
  item.append(term, desc);
  $("loss").append(item);
}
function show(index) {
  current = index;
  const e = events[index],
    { pre, center, post } = e.sap.counts;
  $("cycle").value = index;
  $("prev").disabled = index === 0;
  $("next").disabled = index === events.length - 1;
  set(
    "clock",
    "Relative flux · ppm   /   Centre " + e.center + " BTJD   /   Shaded core",
  );
  set(
    "gap",
    e.state !== "unsupported"
      ? ""
      : !e.rows.length
        ? "No timed samples."
        : e.sap.status === "nonpositive_baseline" ||
            e.pdc.status === "nonpositive_baseline"
          ? "Nonpositive baseline. Paired comparison unavailable."
          : "Insufficient common samples. Paired comparison unavailable.",
  );
  set("delta", ppm(e.delta_ppm));
  $("loss").replaceChildren();
  measure("● SAP", ppm(e.sap.loss));
  measure("+ PDCSAP", ppm(e.pdc.loss));
  measure("SAP baseline", number(e.sap.baseline, 4));
  measure("PDCSAP baseline", number(e.pdc.baseline, 4));
  set(
    "state",
    e.state === "unsupported"
      ? "No comparison"
      : e.state === "both"
        ? "Both reach the cut"
        : e.state === "neither"
          ? "Both below the cut"
          : e.state + " reaches the cut",
  );
  set("cut", number(d.threshold) + " ppm loss cut · descriptive only");
  set(
    "support",
    "Before / centre / after · " +
      [pre, center, post].join(" / ") +
      ". " +
      e.sap.rejected +
      " of " +
      e.rows.length +
      " timed rows excluded. Baselines in " +
      d.unit +
      ".",
  );
  [...$("events").children].forEach((tr, j) => {
    tr.classList.toggle("chosen", j === index);
    tr.querySelector("button").setAttribute("aria-pressed", j === index);
  });
  sample(positions[index]);
  set(
    "live",
    "Cycle " +
      e.cycle +
      ". " +
      $("state").textContent +
      ". Change " +
      ppm(e.delta_ppm),
  );
}
function start() {
  set(
    "target",
    (d.simulated ? "Simulated · TIC " : "TIC ") +
      identity.TICID +
      " · Sector " +
      identity.SECTOR +
      " · SPOC " +
      identity.DATA_REL,
  );
  set(
    "timing",
    "Period " + d.period + " days   /   Duration " + d.duration + " hours",
  );
  set("total", number(d.counts.common, 0) + " of " + number(d.counts.timed, 0));
  set(
    "inputs",
    "BTJD = BJD (TDB) − 2457000. Epoch " +
      d.epoch +
      " BTJD. Require " +
      d.minimum +
      " pairs in each band. " +
      identity.PROCVER +
      " · camera " +
      identity.CAMERA +
      " · CCD " +
      identity.CCD +
      ".",
  );
  set(
    "history",
    Object.entries(corrections)
      .map(([k, v]) => k + " " + (v ?? "unknown"))
      .join(" · "),
  );
  set(
    "provenance",
    "Source SHA-256 · " + d.source_sha256 + " " + d.notices.join(" · "),
  );
  $("guide").onclick = () => $("panel").showModal();
  $("close").onclick = () => $("panel").close();
  $("theme").onchange = () => {
    document.documentElement.dataset.theme = $("theme").value;
    if (events.length) draw();
  };
  if (!events.length) {
    $("empty").hidden = false;
    return;
  }
  $("content").hidden = false;
  for (const [i, e] of events.entries()) {
    $("cycle").add(new Option("Cycle " + e.cycle, i));
    const tr = $("events").insertRow();
    const th = document.createElement("th"),
      button = document.createElement("button");
    button.textContent = e.cycle;
    button.setAttribute("aria-label", "Inspect cycle " + e.cycle);
    button.onclick = () => {
      show(i);
      $("cycle").focus();
    };
    th.append(button);
    tr.append(th);
    for (const v of [
      e.center,
      number(e.sap.loss),
      number(e.pdc.loss),
      number(e.delta_ppm),
      e.sap.rejected,
      e.state,
    ])
      tr.insertCell().textContent = v;
  }
  set(
    "changes",
    events.filter((e) => e.state.endsWith("only")).length +
      " changed at the cut · " +
      events.filter((e) => e.state === "unsupported").length +
      " unsupported",
  );
  $("cycle").onchange = () => show(+$("cycle").value);
  $("prev").onclick = () => show(current - 1);
  $("next").onclick = () => show(current + 1);
  $("samples").oninput = () => sample(+$("samples").value);
  $("back").onclick = () => sample(positions[current] - 1);
  $("forward").onclick = () => sample(positions[current] + 1);
  for (const key of layers)
    $(key).onclick = () => {
      layer = key;
      for (const id of layers) $(id).setAttribute("aria-pressed", id === key);
      draw();
    };
  $("curve").onclick = (ev) => {
    let best = null,
      distance = 18;
    for (const [x, y, i] of marks) {
      const delta = Math.hypot(x - ev.offsetX, y - ev.offsetY);
      if (delta < distance) {
        distance = delta;
        best = i;
      }
    }
    if (best !== null) sample(best);
  };
  window.addEventListener("resize", draw);
  show(0);
}
start();
