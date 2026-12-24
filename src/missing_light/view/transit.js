"use strict";
const $ = (id) => document.getElementById(id),
  put = (id, v) => ($(id).textContent = v);
const d = JSON.parse($("data").textContent),
  rows = d.rows,
  sigs = d.signals;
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
panel("compare", "alternatives");
put(
  "target",
  d.target +
    " · " +
    d.sectors.length +
    " training " +
    (d.sectors.length === 1 ? "visit" : "visits"),
);
put(
  "domain",
  d.limits.periods.join("–") +
    " days · " +
    d.limits.hours.join(", ") +
    " h · " +
    fmt(rows.length) +
    " samples",
);
put("state", cap(d.status));
put(
  "meaning",
  sigs.length
    ? (d.threshold_crossed ? "Threshold crossed" : "Below cut") +
        " · " +
        (sigs.length === 2 ? "Two signals retained" : "One leading fit")
    : "No supported fit",
);
put("origin", "Day zero · JD " + d.origin + " TDB");
append(
  "provenance",
  "p",
  d.limits.density.join("–") +
    " g/cm³ · " +
    (d.density_fallback ? "Fallback density range" : "Supplied density range") +
    " · " +
    fmt(d.limits.drift * 100) +
    "% drift budget.",
);
d.sectors.forEach((v, i) => {
  append(
    "provenance",
    "p",
    v.name +
      " · " +
      v.column +
      " · " +
      fmt(v.exposure_s) +
      " s · " +
      v.used +
      " used · " +
      v.excluded +
      " excluded · " +
      v.source,
  );
  $("visit").add(new Option(v.name, i));
});
if (d.later) append("provenance", "p", "Withheld visit · " + d.later.source);
let selected = 0,
  sample = null,
  points = [],
  locations = [],
  limit = 0;
function isShared(i) {
  return sigs.length === 2 && sigs.every((r) => r.integrated[i] > 1e-5);
}
function compare() {
  $("checks").replaceChildren();
  const say = (t) => append("checks", "p", t),
    title = (t) => append("checks", "h3", t);
  const box = d.search.boxes[0],
    lead = d.search.peaks[0];
  const summary = (r) =>
    fmt(r.period, 7) + " d · " + r.hours + " h · score " + fmt(r.score);
  title("On the same observations");
  say(
    fmt(d.search.spectrum.length) +
      " screened periods · threshold " +
      fmt(d.limits.threshold) +
      ". These scores are conditional on the chosen clocks.",
  );
  say("Transit · " + summary(lead));
  say(box ? "Midpoint box · " + summary(box) : "No supported box.");
  say(
    "Residual scatter / stated error " +
      fmt(d.noise.scatter) +
      ". Lag correlation outside primary " +
      fmt(d.noise.lag_one) +
      ".",
  );
  if (d.search.peaks.length > 1) {
    title("Competing periods");
    for (const r of d.search.peaks.slice(1))
      say(cap(r.shape) + " · " + summary(r));
  }
  title("After the first signal");
  if (!d.second)
    say(
      "Residual search requires a crossing without a competitive harmonic model.",
    );
  else if (!d.second.tests.length) say("No additional supported fit.");
  else
    for (const r of d.second.tests) {
      say(
        cap(r.verdict) +
          " · " +
          summary(r.secondary) +
          ". " +
          r.overlap +
          " overlapping samples. Outside the primary guard, score " +
          fmt(r.unmasked?.score) +
          " over " +
          r.independent_cycles +
          " cycles.",
      );
    }
  title("Harmonics · Signal " + (selected + 1));
  say(
    "Positive ΔBIC favours this transit over the harmonic model at fixed periods. Values up to 6 leave a competing explanation.",
  );
  for (const r of sigs[selected].harmonics.tests)
    say(fmt(r.period, 7) + " d · ΔBIC " + fmt(r.delta_bic));
  title("Training visits");
  d.sectors.forEach((v, i) => {
    const local = d.search.individual[i],
      dep = sigs[selected].season_depths[i];
    say(
      v.name +
        " · " +
        (dep
          ? fmt(dep.depth_ppm, 1) +
            " ± " +
            fmt(dep.error_ppm, 1) +
            " ppm at the shared clock"
          : "Insufficient phase support") +
        ". " +
        (local
          ? "Separate screen maximum " + summary(local)
          : "No positive maximum") +
        ".",
    );
  });
}
function later() {
  const r = d.later?.signals[selected];
  $("reveal").hidden = !r;
  put(
    "laterHeading",
    d.later?.name ? "Withheld · " + d.later.name : "Later visit",
  );
  put("verdict", r ? cap(r.status) : "");
  if (!r) {
    put(
      "prediction",
      d.later
        ? "No timed measurements in the withheld visit."
        : d.prediction
          ? "No later data evaluated. Save this search with --save, then compare a separate visit with --reveal."
          : "A prediction needs a primary score of 3 and three sampled cycles.",
    );
    return;
  }
  put(
    "prediction",
    "At the frozen clock, Δχ² " +
      fmt(r.delta_chi2) +
      ". " +
      (r.best_offset_hours == null
        ? "No measurable offset."
        : "Best diagnostic shift " +
          fmt(60 * r.best_offset_hours, 1) +
          " min. The prediction stays fixed."),
  );
  const select = $("event");
  select.replaceChildren();
  r.events.forEach((v, i) =>
    select.add(new Option(v.cycle + " · " + v.status, i)),
  );
  select.disabled = !r.events.length;
  select.onchange = () => {
    const event = r.events[select.value];
    put(
      "eventInfo",
      event
        ? "JD " +
            Number(event.jd).toFixed(6) +
            " TDB · " +
            fmt(100 * event.fraction, 1) +
            "% covered · timing σ " +
            fmt(event.sigma_days == null ? null : event.sigma_days * 1440, 2) +
            " min"
        : "No predicted cycles in this visit.",
    );
  };
  select.onchange();
}
function timing() {
  const r = d.later?.signals[selected];
  if (!r) return;
  const el = $("timing"),
    w = el.clientWidth,
    h = el.clientHeight;
  el.replaceChildren();
  const data = r.offset_scan;
  const hi = Math.max(1, ...data.map((r) => r.delta_chi2)),
    lo = Math.min(0, ...data.map((r) => r.delta_chi2));
  const x = (t) => 52 + ((w - 66) * (1 + t / sigs[selected].hours)) / 2,
    y = (v) => 16 + ((h - 48) * (hi - v)) / (hi - lo);
  label(el, 45, 20, fmt(hi, 0), "end");
  label(el, 45, h - 30, fmt(lo, 0), "end");
  line(el, "M52 " + y(0) + "H" + (w - 14));
  line(el, "M" + x(0) + " 10V" + (h - 28), "var(--accent)", 1, "3 3");
  line(
    el,
    data
      .map((d, i) => (i ? "L" : "M") + x(d.hours) + " " + y(d.delta_chi2))
      .join(""),
    "var(--data)",
    2,
  );
  mark(el, "circle", {
    cx: x(0),
    cy: y(r.delta_chi2),
    r: 4,
    fill: "var(--accent)",
  });
  label(el, 52, h - 7, "−" + fmt(sigs[selected].hours) + " h");
  label(el, x(0), h - 7, "Frozen", "middle");
  label(el, w - 14, h - 7, "+" + fmt(sigs[selected].hours) + " h", "end");
}
function plot() {
  const el = $("plot"),
    w = el.clientWidth,
    h = el.clientHeight;
  el.replaceChildren();
  locations = [];
  const r = sigs[selected],
    bound = r.curves.hours.at(-1);
  const left = 55,
    right = w - 10;
  const x = (t) => left + ((right - left) * (1 + t / bound)) / 2;
  const y = (ppm, base) => base - (ppm * (h - 82)) / (4 * limit);
  const top = 19 + (h - 82) / 4,
    bottom = h - 37 - (h - 82) / 4;
  for (const [base, title] of [
    [top, "Isolated flux · ppm"],
    [bottom, "Residual · ppm"],
  ]) {
    label(el, left, base - (h - 82) / 4 + 3, title);
    line(el, "M" + left + " " + base + "H" + right);
    for (const v of [0, -limit * 0.85]) {
      label(el, left - 7, y(v, base) + 4, fmt(v, 0), "end");
    }
  }
  label(el, left, h - 7, "−" + fmt(bound) + " h");
  label(el, right, h - 7, "+" + fmt(bound) + " h", "end");
  label(el, x(0), h - 7, "Centre", "middle");
  line(el, "M" + x(0) + " 25V" + (h - 29), "var(--border)", 1, "2 5");
  let paths = ["", ""];
  for (const [i, dt] of points) {
    const px = x(dt),
      py = y(-d.residual[i] - r.depth_ppm * r.integrated[i], top);
    const ry = y(-d.residual[i], bottom);
    locations.push([i, px, py, ry]);
    const both = isShared(i);
    for (const height of [py, ry]) {
      paths[Number(both)] +=
        "M" +
        px.toFixed(2) +
        " " +
        height.toFixed(2) +
        (both ? "m-3 0l3 3 3-3-3-3z" : "h.25");
    }
  }
  mark(el, "path", {
    d: paths[0],
    stroke: "var(--data)",
    "stroke-linecap": "round",
    "stroke-width": 3,
    opacity: 0.62,
  });
  line(el, paths[1], "var(--accent)", 1.4);
  const seconds = d.sectors[rows[sample]?.sector ?? 0].exposure_s;
  for (const profile of r.curves.profiles) {
    if (profile.seconds && Math.abs(profile.seconds - seconds) > 1e-5) continue;
    const path = profile.model
      .map(
        (loss, j) =>
          (j ? "L" : "M") +
          x(r.curves.hours[j]) +
          " " +
          y(-loss * r.depth_ppm, top),
      )
      .join("");
    line(
      el,
      path,
      profile.seconds ? "var(--accent)" : "var(--dim)",
      profile.seconds ? 2.2 : 1.4,
      profile.seconds ? "none" : "5 4",
    );
  }
  const location = locations.find((p) => p[0] === sample);
  if (location) {
    const [, px, py, ry] = location;
    line(el, "M" + px + " " + py + "V" + ry, "var(--accent)", 1, "3 3");
    for (const cy of [py, ry])
      mark(el, "circle", {
        cx: px,
        cy,
        r: 5.5,
        fill: "none",
        stroke: "var(--ink)",
        "stroke-width": 1.7,
      });
  }
}
function selectSample(i) {
  sample = i;
  const r = sigs[selected],
    row = rows[i];
  const k = points.findIndex((p) => p[0] === i);
  $("sample").value = Math.max(0, k);
  put(
    "sampleLabel",
    row
      ? "Exposure " + (k + 1) + " of " + points.length
      : "No samples in this window",
  );
  put(
    "stamp",
    row
      ? "JD " +
          row.jd +
          " TDB · " +
          d.sectors[row.sector].name +
          " · Cadence " +
          row.cadence
      : "",
  );
  put("observed", row ? fmt(row.ppm) + " ± " + fmt(row.sigma) + " ppm" : "");
  put(
    "fraction",
    row
      ? fmt(d.sectors[row.sector].exposure_s) +
          " s · " +
          fmt(100 * r.integrated[i], 1) +
          "% of fitted depth"
      : "",
  );
  $("sample").setAttribute(
    "aria-valuetext",
    $("sampleLabel").textContent + " " + $("stamp").textContent,
  );
  plot();
}
function change() {
  const r = sigs[selected],
    sector = Number($("visit").value);
  [...$("pick").children].forEach((b, i) =>
    b.setAttribute("aria-pressed", String(i === selected)),
  );
  const bound = r.curves.hours.at(-1);
  points = [];
  limit = Math.max(1, Math.abs(r.depth_ppm));
  rows.forEach((row, i) => {
    const phase = (row.day - r.epoch) / r.period;
    const dt = (phase - Math.round(phase)) * 24 * r.period;
    if (Math.abs(dt) > bound) return;
    limit = Math.max(
      limit,
      Math.abs(d.residual[i]),
      Math.abs(d.residual[i] + r.integrated[i] * r.depth_ppm),
    );
    if (sector < 0 || row.sector === sector) points.push([i, dt]);
  });
  limit *= 1.15;
  points.sort((a, b) => a[1] - b[1]);
  $("sample").max = Math.max(0, points.length - 1);
  $("sample").disabled = points.length < 2;
  $("overlap").hidden = $("shared").hidden = sigs.length < 2;
  $("overlap").disabled = !points.some(([i]) => isShared(i));
  put(
    "shape",
    cap(r.shape) + " chord · " + (r.period < 1 ? "Sub-day" : "Periodic"),
  );
  put("period", fmt(r.period, 7) + " days");
  put(
    "geometry",
    fmt(r.hours * 60, 1) +
      " min · " +
      r.cycles +
      " cycles · score " +
      fmt(r.score),
  );
  put("depth", fmt(r.depth_ppm, 1) + " ± " + fmt(r.error_ppm, 1) + " ppm");
  put("depthNote", "Shared across visits · conditional error");
  const local = r.season_depths[sector];
  put("visitTitle", sector < 0 ? "Season agreement" : d.sectors[sector].name);
  put(
    "support",
    sector < 0
      ? r.depth_dof
        ? "Depth χ² " +
          fmt(r.depth_chi2) +
          " across " +
          (r.depth_dof + 1) +
          " supported visits."
        : "One supported visit."
      : local
        ? fmt(local.depth_ppm, 1) +
          " ± " +
          fmt(local.error_ppm, 1) +
          " ppm at this clock."
        : "No independent depth estimate.",
  );
  const alt = r.harmonics.best;
  put(
    "rival",
    alt
      ? (r.harmonics.competitive ? "Competitive" : "Weaker") +
          " harmonic fit at " +
          fmt(alt.period, 6) +
          " days · ΔBIC " +
          fmt(alt.delta_bic)
      : "Insufficient harmonic support.",
  );
  later();
  timing();
  compare();
  selectSample(
    points.some(([i]) => i === sample)
      ? sample
      : (points[Math.floor(points.length / 2)]?.[0] ?? null),
  );
}
$("plot").onclick = (e) => {
  const nearest = locations.reduce(
    (best, [i, x, y, z]) => {
      const delta = Math.hypot(
        x - e.offsetX,
        Math.min(Math.abs(y - e.offsetY), Math.abs(z - e.offsetY)),
      );
      return delta < best.delta ? { delta, i } : best;
    },
    { delta: Infinity },
  );
  if (nearest.i != null) selectSample(nearest.i);
};
$("sample").oninput = (e) => selectSample(points[Number(e.target.value)][0]);
$("visit").onchange = change;
$("overlap").onclick = () => {
  const ids = points.filter(([i]) => isShared(i)).map((p) => p[0]);
  selectSample(ids[(ids.indexOf(sample) + 1) % ids.length]);
};
if (sigs.length) {
  $("atlas").hidden = false;
  sigs.forEach(
    (r, i) =>
      (append(
        "pick",
        "button",
        "Signal " + (i + 1) + " · " + fmt(r.period, 5) + " d",
      ).onclick = () => {
        selected = i;
        change();
      }),
  );
  change();
  new ResizeObserver(() => {
    plot();
    timing();
  }).observe($("plot"));
} else $("empty").hidden = false;
