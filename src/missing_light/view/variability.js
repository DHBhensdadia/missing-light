"use strict";
const $ = (id) => document.getElementById(id),
  put = (id, v) => ($(id).textContent = v);
const d = JSON.parse($("data").textContent),
  meta = d.metadata,
  rows = d.reductions,
  t = d.time,
  flux = d.flux_ppm,
  end = t.at(-1);
const format = (x, n = 2) =>
  x == null ? "—" : x.toLocaleString("en-US", { maximumFractionDigits: n });
const names = {
  input: "Input",
  sequential: "Sequential",
  joint: "Joint",
  short_gp: "Short GP",
  long_gp: "Long GP",
  shared: "Comparison stars",
};
const info = {
  input: "Original normalized column. No local model has been subtracted.",
  sequential: "Fit rotation and its first harmonic, then search the residuals.",
  joint: "Fit the same harmonics and a transit together at each trial clock.",
  short_gp: "An exponential Gaussian process varies on one transit duration.",
  long_gp: "An exponential Gaussian process varies on five transit durations.",
  shared:
    "Regularized comparison-star regression trained outside the supplied events.",
};
function elem(parent, tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  parent.append(node);
  return node;
}
function svg(parent, tag, attr, text = "") {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attr)) node.setAttribute(k, v);
  node.textContent = text;
  parent.append(node);
  return node;
}
function table(id, title, headers, values) {
  const el = elem($(id), "table", "");
  elem(el, "caption", title);
  const head = elem(el, "thead", "");
  const tr = elem(head, "tr", "");
  for (const h of headers) elem(tr, "th", h).scope = "col";
  const body = elem(el, "tbody", "");
  for (const row of values) {
    const line = elem(body, "tr", "");
    for (const v of row) elem(line, "td", v);
  }
}
function line(el, x1, y1, x2, y2, stroke = "var(--line)", dash = "") {
  svg(el, "line", {
    x1,
    x2,
    y1,
    y2,
    stroke,
    "stroke-dasharray": dash || "none",
  });
}
function label(el, x, y, txt, align = "start") {
  svg(el, "text", { x, y, "text-anchor": align }, txt);
}
put("target", meta.target + " · " + meta.observation);
put(
  "meta",
  meta.flux_column +
    " · " +
    format(t.length) +
    " samples · " +
    d.segments.length +
    " segments",
);
put(
  "source",
  meta.product +
    " · " +
    meta.release +
    " · " +
    meta.flux_unit +
    " · Table SHA-256 " +
    d.source,
);
put(
  "conditions",
  "Grid of " +
    d.grid.periods.length +
    " periods · " +
    d.grid.hours +
    " h duration · " +
    d.gap_hours +
    " h gap · " +
    d.exposure_s +
    " s exposure. " +
    (d.mask
      ? "Known clock at " +
        d.mask.epoch +
        " d with period " +
        d.mask.period +
        " d. Excluded from activity and GP fits."
      : "No known clock excluded."),
);
put(
  "origin",
  "TDB · JD " +
    meta.reference_jd +
    " + " +
    (Number(d.normalization.origin) === 0 ? "0" : d.normalization.origin) +
    " d",
);
put(
  "verdict",
  d.summary.reversal
    ? "Alerts disagree"
    : d.summary.alerts.length
      ? "All available fits alert"
      : "No alert",
);
put(
  "rule",
  d.summary.completed +
    " of " +
    d.summary.attempted +
    " fits available. Bars show score against the threshold of " +
    format(d.grid.threshold) +
    ".",
);
const depths = d.summary.depth_ppm;
put(
  "extent",
  depths.length
    ? "Fitted depth · " +
        format(depths[0], 1) +
        " to " +
        format(depths.at(-1), 1) +
        " ppm"
    : "No supported transit box",
);
$("theme").onchange = () =>
  (document.documentElement.dataset.theme = $("theme").value);
$("guide").onclick = () => $("guidePanel").showModal();
$("dismiss").onclick = () => $("guidePanel").close();
const buttons = {},
  maxScore = Math.max(d.summary.maximum, d.grid.threshold) * 1.05;
let selected = rows.joint.status === "ok" ? "joint" : "input",
  cursor = Math.floor(t.length / 2),
  focus = t[cursor];
for (const [key, name] of Object.entries(names)) {
  const row = rows[key],
    button = elem($("methods"), "button", "");
  buttons[key] = button;
  elem(button, "span", name);
  elem(
    button,
    "small",
    row.status === "ok" ? format(row.score) : "Unavailable",
  );
  if (row.status !== "ok") {
    button.disabled = true;
    elem(button, "small", row.reason).style.gridColumn = "1 / -1";
    continue;
  }
  const bar = elem(button, "span", "");
  bar.className = "mark";
  bar.style.setProperty("--score", (100 * row.score) / maxScore + "%");
  bar.style.setProperty("--cut", (100 * d.grid.threshold) / maxScore + "%");
  elem(button, "small", row.period ? format(row.period, 6) + " d" : "No clock");
  elem(button, "small", row.alert ? "Alert" : "Below cut");
  button.onclick = () => {
    selected = key;
    draw();
  };
}
const refs = rows.shared.references || [];
$("references").hidden = !refs.length;
for (const r of refs)
  elem(
    $("refList"),
    "p",
    r.target +
      " · " +
      (r.held_out ? "Holdout · " : "") +
      (r.reason || "Included") +
      " · Event loss " +
      format(r.loss_ppm) +
      " ppm",
  );
function near(day) {
  let i = 0;
  for (let j = 1; j < t.length; j++)
    if (Math.abs(t[j] - day) < Math.abs(t[i] - day)) i = j;
  return i;
}
function series(el, indices, x, y, values, color, size) {
  const path = indices
    .map(
      (i) => "M" + x(t[i]).toFixed(2) + " " + y(values[i]).toFixed(2) + "h.1",
    )
    .join("");
  svg(el, "path", {
    d: path,
    stroke: color,
    "stroke-linecap": "round",
    "stroke-width": size,
    opacity: 0.82,
  });
}
const all = t.map((v, i) => i),
  starts = new Set(d.segments.map((s) => s[0]));
const slider = $("sample");
slider.max = t.length - 1;
const residual = {},
  bounds = [1, 1];
for (const [key, row] of Object.entries(rows))
  if (row.status === "ok") {
    residual[key] = flux.map((v, i) => v - row.baseline_ppm[i]);
    for (const i of all) {
      bounds[0] = Math.max(
        bounds[0],
        Math.abs(flux[i]),
        Math.abs(row.baseline_ppm[i]) + (row.sigma_ppm?.[i] || 0),
      );
      bounds[1] = Math.max(bounds[1], Math.abs(residual[key][i]));
    }
  }
function draw() {
  if ($("view").value === "noise") return noise();
  if ($("view").value === "activity") return activity();
  for (const [key, b] of Object.entries(buttons))
    b.setAttribute("aria-pressed", key === selected);
  const row = rows[selected],
    trend = row.baseline_ppm,
    unc = row.sigma_ppm;
  $("sigma").hidden = !unc;
  $("trendKey").hidden = selected === "input";
  $("boxKey").hidden = !row.in_box.length;
  put("fit", names[selected]);
  put(
    "estimate",
    row.period
      ? format(row.period, 6) +
          " d · " +
          format(row.depth_ppm, 1) +
          " ppm · score " +
          format(row.score)
      : "No supported box",
  );
  put(
    "explanation",
    info[selected] +
      (row.hours ? " Scale " + format(row.hours) + " h." : "") +
      (row.improves_validation === false
        ? " Held-out errors did not improve."
        : ""),
  );
  const el = $("trace");
  el.replaceChildren();
  const W = el.clientWidth,
    L = Math.min(80, W * 0.27),
    w = W - L - 6;
  const duration = (+$("zoom").value * d.grid.hours) / 24 || end;
  if (Math.abs(t[cursor] - focus) > duration / 2) focus = t[cursor];
  const lo = Math.max(0, Math.min(end - duration, focus - duration / 2)),
    hi = Math.min(end, lo + duration);
  const x = (v) => L + (w * (v - lo)) / (hi - lo),
    indices = all.filter((i) => t[i] >= lo && t[i] <= hi);
  const inBox = row.in_box;
  let last = -2;
  let band;
  for (const i of inBox) {
    if (t[i] < lo || t[i] > hi) continue;
    const px = x(t[i]);
    if (i !== last + 1 || starts.has(i) || t[i] - t[last] > d.grid.hours / 24) {
      band = svg(el, "rect", {
        x: px,
        y: 7,
        width: 2,
        height: 272,
        fill: "var(--accent)",
        "fill-opacity": 0.1,
      });
    } else
      band.setAttribute(
        "width",
        Math.max(2, px - Number(band.getAttribute("x"))),
      );
    last = i;
  }
  for (const panel of [0, 1]) {
    const mid = panel ? 219 : 68,
      y = (v) => mid - (55 * v) / bounds[panel];
    for (const value of [-bounds[panel], 0, bounds[panel]]) {
      line(el, L, y(value), W - 6, y(value), "var(--line)", value ? "3 4" : "");
      label(el, L - 5, y(value) + 4, Number(value.toPrecision(4)), "end");
    }
    if (panel) label(el, 0, 145, "Residual · ppm");
    const v = panel ? residual[selected] : flux;
    series(
      el,
      indices,
      x,
      y,
      v,
      "var(--data)",
      indices.length > 800 ? 1.7 : 3.4,
    );
    if (!panel && selected !== "input") {
      let upper = [],
        lower = [],
        path = "";
      function finish() {
        if (upper.length)
          svg(el, "path", {
            d: "M" + upper.join("L") + "L" + lower.reverse().join("L") + "Z",
            fill: "var(--accent)",
            opacity: 0.23,
          });
        upper = [];
        lower = [];
      }
      for (const i of indices) {
        if (starts.has(i)) finish();
        const px = x(t[i]).toFixed(2) + " ";
        path +=
          (starts.has(i) || !path ? "M" : "L") + px + y(trend[i]).toFixed(2);
        if (unc) {
          upper.push(px + y(trend[i] + unc[i]));
          lower.push(px + y(trend[i] - unc[i]));
        }
      }
      finish();
      svg(el, "path", {
        d: path,
        stroke: "var(--accent)",
        "stroke-width": 1.7,
        fill: "none",
      });
    }

    svg(el, "circle", {
      cx: x(t[cursor]),
      cy: y(v[cursor]),
      r: 4,
      stroke: "var(--ink)",
      fill: "var(--base)",
    });
  }
  line(el, x(t[cursor]), 4, x(t[cursor]), 280, "var(--ink)", "3 3");
  label(el, L, 304, format(lo, 5) + " d");
  label(el, W - 6, 304, format(hi, 5) + " d", "end");
  el.onclick = (e) => {
    cursor = near(
      lo + ((e.clientX - el.getBoundingClientRect().left - L) * (hi - lo)) / w,
    );
    draw();
  };
  slider.value = cursor;
  slider.setAttribute("aria-valuetext", d.offsets[cursor] + " days");
  $("peak").disabled = !row.period;
  put(
    "point",
    "Cadence " +
      d.cadences[cursor] +
      " · TDB offset " +
      d.offsets[cursor] +
      " d · Input " +
      format(flux[cursor]) +
      " ppm · Fit " +
      format(trend[cursor]) +
      (unc ? " ± " + format(unc[cursor]) : "") +
      " ppm · Residual " +
      format(residual[selected][cursor]) +
      " ppm" +
      (d.excluded.includes(cursor) ? " · Clock mask" : "") +
      (inBox.includes(cursor) ? " · Inside fitted box" : ""),
  );
}
slider.oninput = () => {
  cursor = +slider.value;
  draw();
};
$("zoom").onchange = () => {
  focus = t[cursor];
  draw();
};
$("peak").onclick = () => {
  const r = rows[selected];
  const cycle = (i) => Math.round((t[i] - r.epoch) / r.period);
  const inside = r.in_box.includes(cursor);
  const next =
    r.in_box.find(
      (i) => i > cursor && (!inside || cycle(i) !== cycle(cursor)),
    ) ?? r.in_box[0];
  const day = r.epoch + Math.round((t[next] - r.epoch) / r.period) * r.period;
  cursor = r.in_box.reduce(
    (a, i) => (Math.abs(t[i] - day) < Math.abs(t[a] - day) ? i : a),
    next,
  );
  focus = t[cursor];
  draw();
};
const bins = d.noise;
table(
  "bins",
  "Disjoint averages",
  ["Hours", "Windows", "MAD¹ ppm", "White ppm"],
  bins.map((b) => [
    format(b.hours, 4),
    b.windows,
    format(b.ppm),
    format(b.white_ppm),
  ]),
);
put(
  "noiseNote",
  "¹ Scaled median absolute deviation. At least eight populated windows are required. Transit duration " +
    format(d.grid.hours) +
    " h.",
);
function noise() {
  const el = $("scale");
  el.replaceChildren();
  const left = 61,
    right = el.clientWidth - 15;
  const log = (v) => Math.log10(Math.max(v, 1e-6));
  const values = bins.flatMap((b) => [b.ppm, b.white_ppm]).filter((v) => v > 0);
  if (!values.length) {
    label(el, 5, 70, "Too little support");
    return;
  }
  const a = Math.floor(log(Math.min(...values))),
    b = Math.max(a + 1, Math.ceil(log(Math.max(...values))));
  const x = (v) =>
    left +
    ((right - left) * (log(v) - log(bins[0].hours))) /
      (log(bins.at(-1).hours) - log(bins[0].hours));
  const y = (v) => 185 - (160 * (log(v) - a)) / (b - a);
  for (const v of [a, (a + b) / 2, b]) {
    line(el, left, y(10 ** v), right, y(10 ** v));
    label(el, 0, y(10 ** v) + 4, Number((10 ** v).toPrecision(3)));
  }
  label(el, 0, 12, "ppm");
  label(el, left, 220, format(bins[0].hours, 4) + " h");
  label(el, right, 220, format(bins.at(-1).hours) + " h", "end");
  for (const key of ["white_ppm", "ppm"]) {
    let prev = null;
    const ref = key === "white_ppm",
      ink = ref ? "var(--dim)" : "var(--accent)";
    for (const item of bins) {
      if (!item.supported || !item[key]) {
        prev = null;
        continue;
      }
      const pos = [x(item.hours), y(item[key])];
      if (prev) line(el, ...prev, ...pos, ink, ref ? "4 4" : "");
      svg(el, "circle", { cx: pos[0], cy: pos[1], r: ref ? 2 : 4, fill: ink });
      prev = pos;
    }
  }
}
const rot = d.rotation,
  activityData = d.flares;
put(
  "rotation",
  rot.period ? format(rot.period, 5) + " d candidate" : "No estimate",
);
put(
  "confidence",
  rot.period
    ? "Sinusoidal power " +
        format(rot.power, 3) +
        (rot.edge ? " · Grid boundary" : "") +
        " · Compare visit powers below."
    : rot.reason,
);
for (const a of rot.alternatives) {
  const p = elem($("aliases"), "p", "");
  elem(
    p,
    "strong",
    a.ratio +
      " ×  · " +
      format(a.period, 5) +
      " d" +
      (a.in_range ? "" : " · outside grid"),
  );
  elem(
    p,
    "span",
    "Lag " + format(a.correlation, 3) + " · " + format(a.pairs) + " pairs",
  );
  elem(
    p,
    "div",
    "Visit powers · " + a.segments.map((v) => format(v, 3)).join(" / "),
  );
}
const peaks = activityData.events;
put(
  "flareCount",
  peaks.length +
    " candidates in " +
    format(activityData.observed_days, 3) +
    " sampled days · Markers show peak times",
);
for (const [i, e] of peaks.entries())
  $("flare").add(
    new Option(
      "Day " +
        format(e.day, 4) +
        " · " +
        format(e.duration_minutes, 1) +
        " min",
      i,
    ),
  );
$("flare").disabled = $("locate").disabled = !peaks.length;
table(
  "recovery",
  "Flare recovery by peak and decay",
  ["Peak", "Decay (min)", "Recovered", "Missed"],
  activityData.trials.map((r) => [
    r.peak_sigma + " σ",
    format(r.decay_minutes, 3),
    r.recovered + " / " + r.attempted,
    r.missed,
  ]),
);
function activity() {
  const el = $("recurrence");
  el.replaceChildren();
  const x = (v) => 5 + ((el.clientWidth - 10) * v) / end,
    y = (v) => 75 - (52 * v) / bounds[0];
  series(el, all, x, y, flux, "var(--data)", 1.5);
  for (const [i, e] of peaks.entries()) {
    line(el, x(e.day), 6, x(e.day), y(flux[e.index]), "var(--accent)");
    if (+$("flare").value === i)
      svg(el, "circle", {
        cx: x(e.day),
        cy: y(flux[e.index]),
        r: 5,
        fill: "none",
        stroke: "var(--ink)",
      });
  }
  label(el, 0, 145, "0 d");
  label(el, el.clientWidth, 145, format(end, 4) + " d", "end");
}
$("flare").onchange = activity;
function change() {
  for (const name of ["compare", "noise", "activity"])
    $(name).hidden = $("view").value !== name;
  draw();
}
$("locate").onclick = () => {
  cursor = peaks[+$("flare").value].index;
  focus = t[cursor];
  $("zoom").value = "3";
  $("view").value = "compare";
  change();
  slider.focus();
};
$("view").onchange = change;
new ResizeObserver(draw).observe(document.querySelector("main"));
draw();
