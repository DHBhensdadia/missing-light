"use strict";
const $ = (id) => document.getElementById(id),
  put = (id, v) => ($(id).textContent = v);
const d = JSON.parse($("data").textContent),
  rows = d.rows,
  events = d.events,
  aggregate = d.aggregate,
  clock = d.clock;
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

panel("weights", "influence");
panel("times", "contacts");
panel("shape", "mirror");
const optionFor = (id, text, i) => $(id).add(new Option(text, String(i)));
const result = (v, s, unit, p = 2) => `${fmt(v, p)} ± ${fmt(s, p)} ${unit}`;
const depth = (value) => result(value.ppm, value.error_ppm, "ppm", 1);
const title = (id, v) => append(id, "h3", v);
const note = (id, v) => append(id, "p", v);
put("target", d.target);
put(
  "domain",
  `${count(rows.length, "exposure")} · ${count(d.sectors.length, "visit")} · ${d.trial.origin === "searched" ? "Search-selected" : d.trial.origin === "fixed" ? "Preselected" : "Unspecified"} trial clock`,
);
put("basis", `${cap(d.flux.state)} flux · pooled depth`);
put("measure", aggregate ? depth(aggregate.depth.input) : "No pooled depth");
put(
  "signal",
  aggregate
    ? `${aggregate.count} of ${events.length} cycles measured · S/N ${fmt(aggregate.snr)}`
    : "No supported events",
);
put(
  "metadata",
  `Trial JD ${d.trial.epoch} · ${d.trial.period_days} d · ${d.trial.hours} h · ${d.trial.origin} · ${d.specification}`,
);
for (const s of d.sectors)
  note(
    "details",
    `${s.name} · ${s.column} · ${s.exposure_s} s · ${s.used} used · ${s.excluded} excluded · ${s.source}`,
  );
$("weights").hidden = !aggregate;
if (aggregate) {
  const h = aggregate.depth.host,
    observed = aggregate.depth.input;
  const correction =
    d.flux.state === "corrected"
      ? "Correction already applied"
      : d.flux.state === "unknown"
        ? "Unknown correction history"
        : "Aperture flux";
  put(
    "scenario",
    h
      ? `Host estimate · ${depth(h)}${h.physical ? "" : " · outside physical range"}`
      : `${correction} · ${result(observed.percent, observed.error_percent, "%", 5)}`,
  );
  note(
    "shares",
    `Input depth ${depth(observed)} · ${result(observed.percent, observed.error_percent, "%", 5)}. Conditional S/N ${fmt(aggregate.snr)}. Inverse variance weights with a pooled error scale of ${fmt(aggregate.scale)}. Each line omits one cycle in turn.`,
  );
  if (h)
    note(
      "shares",
      `Shared host fraction ${d.flux.fraction} ± ${d.flux.error}. Host depth ${result(h.percent, h.error_percent, "%", 5)}. The shared fraction uncertainty is applied once after pooling.`,
    );
  for (const v of events) {
    title("shares", `Cycle ${v.cycle} · ${v.status}`);
    if (v.usable)
      note(
        "shares",
        `${depth(v.depth.input)} · ${fmt(v.influence.share * 100, 1)}% of weight. Without this cycle · ${v.influence.without_ppm === null ? "no estimate" : fmt(v.influence.without_ppm, 1) + " ppm"}.`,
      );
  }
} else put("scenario", "Inspect individual cycles and missing coverage below.");
function plot(id) {
  const svg = $(id),
    w = svg.clientWidth,
    h = svg.clientHeight;
  svg.replaceChildren();
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
  return { svg, w, h };
}
function nearest(xs, x) {
  let k = 0;
  xs.forEach((v, i) => {
    if (Math.abs(v - x) < Math.abs(xs[k] - x)) k = i;
  });
  return k;
}
function point(svg, cx, cy, r, fill, stroke = fill) {
  mark(svg, "circle", { cx, cy, r, fill, stroke, "stroke-width": 1.5 });
}
function fact(term, v) {
  const div = append("facts", "div", "");
  for (const [tag, txt] of [
    ["dt", term],
    ["dd", v],
  ]) {
    const el = document.createElement(tag);
    el.textContent = txt;
    div.append(el);
  }
}
const current = () => events[$("event").selectedIndex];
function inspect() {
  const event = current();
  if (!event?.fit) return;
  const model = event.alternatives[$("alternative").selectedIndex];
  const values = rows.slice(event.start, event.start + event.count);
  const response = values.map((v, i) => (v.ppm - model.model[i]) / v.sigma);
  const delta = model.delta_chi2;
  put(
    "comparison",
    `${cap(model.kind)} · χ² ${fmt(model.chi2, 1)} · Δχ² ${fmt(delta, 1)} vs transit` +
      (model.kind === "transit" ? "" : " · lower fits closer"),
  );
  const { svg, w, h } = plot("profile");
  const hours = values.map((r) => (r.day - event.day) * 24);
  const span = hours.at(-1) - hours[0];
  const left = 61,
    right = w - 20;
  const x = (v) => left + ((v - hours[0]) * (right - left)) / span;
  const xx = hours.map(x);
  const widths = values.map(
    (r) => ((d.sectors[r.sector].exposure_s / 3600) * (right - left)) / span,
  );
  const start = 60,
    base = h * 0.57,
    zero = h * 0.8;
  const extent = values
    .map((r) => r.ppm)
    .concat(event.model, event.baseline, model.model);
  const lo = Math.min(...extent),
    hi = Math.max(lo + 4, ...extent);
  const y = (v) => start + ((hi - v) / (hi - lo || 1)) * (base - start);
  const scale = Math.max(3, Math.ceil(Math.max(...response.map(Math.abs))));
  const z = (v) => zero - (v * (h * 0.102)) / scale;
  label(svg, 2, 19, "Flux · ppm");
  label(svg, w - 4, 19, "Hours from trial", "end");
  const ticks = w > 470 ? 4 : 2;
  for (let i = 0; i <= ticks; i++) {
    const v = hi - ((hi - lo) * i) / ticks;
    line(svg, `M${left} ${y(v)}H${right}`);
    label(svg, left - 8, y(v) + 4, axis(v, 0), "end");
    const u = hours[0] + (span * i) / ticks;
    label(svg, x(u), h - 5, fmt(u, 2), i === ticks ? "end" : "middle");
  }
  line(svg, `M${left} ${zero}H${right}`, muted, 1, "4 4");
  label(svg, 2, h * 0.657, "Residual · σ");
  label(svg, left - 8, zero + 4, "0", "end");
  label(svg, left - 8, z(scale) + 4, axis(scale, 0), "end");
  label(svg, left - 8, z(-scale) + 4, axis(-scale, 0), "end");
  let prev = -Infinity;
  event.contacts?.times.forEach((r, i) => {
    if (!r) return;
    const cx = x(r.offset_h),
      band = (r.error_h * (right - left)) / span;
    mark(svg, "rect", {
      x: cx - band,
      y: start - 8,
      width: 2 * band,
      height: base - start + 15,
      fill: blue,
      opacity: 0.16,
    });
    line(svg, `M${cx} ${start - 10}V${base + 6}`, muted, 1, "2 4");
    label(
      svg,
      cx,
      cx - prev < 21 ? 29 : 44,
      ["I", "II", "III", "IV"][i],
      "middle",
    );
    prev = cx;
  });
  const [a, b, c, d4] = event.fit.limits_h;
  const [level, slope, amplitude] = event.fit.coef;
  const knots = [hours[0], a, b, c, d4, hours.at(-1)].filter(
    (v) => v >= hours[0] && v <= hours.at(-1),
  );
  line(
    svg,
    knots
      .map((v, i) => {
        const loss = Math.max(
          0,
          Math.min(1, (v - a) / (b - a), (d4 - v) / (d4 - c)),
        );
        return (
          (i ? "L" : "M") + x(v) + " " + y(level + slope * v - amplitude * loss)
        );
      })
      .join(""),
    muted,
    1.7,
    "4 4",
  );
  const trace = values
    .map((v, i) => {
      const half = widths[i] / 2;
      return `M${xx[i] - half} ${y(v.ppm)}h${2 * half}`;
    })
    .join("");
  line(svg, trace, blue, 1.4);
  line(
    svg,
    model.model.map((v, i) => (i ? "L" : "M") + xx[i] + " " + y(v)).join(""),
    amber,
    2,
  );
  for (let i = 0; i < values.length; i++) {
    const r = values.length > 240 ? 0.8 : 1.4;
    point(svg, xx[i], y(values[i].ppm), r, blue);
    point(
      svg,
      xx[i],
      z(response[i]),
      r,
      Math.abs(response[i]) >= 4 ? ink : blue,
    );
  }
  const cursor = $("cursor"),
    marker = mark(svg, "g", {});
  function move() {
    marker.replaceChildren();
    const k = Number(cursor.value),
      p = values[k];
    line(marker, `M${xx[k]} ${start - 6}V${h - 28}`, amber, 1.3, "3 4");
    for (const v of [y(p.ppm), z(response[k])])
      point(marker, xx[k], v, 5, "none", amber);
    const stamp = `JD ${p.jd} · Cadence ${p.cadence} · ${d.sectors[p.sector].exposure_s} s`;
    const value = `${result(p.ppm, p.sigma, "ppm", 1)} · Fit ${fmt(model.model[k], 1)} · Residual ${fmt(response[k])} σ`;
    put("stamp", stamp);
    put("value", value);
    cursor.setAttribute("aria-valuetext", stamp + " · " + value);
    $("worst").value = String(k);
  }
  cursor.oninput = move;
  svg.onclick = (e) => {
    cursor.value = nearest(xx, e.clientX - svg.getBoundingClientRect().left);
    move();
  };
  $("worst").onchange = () => {
    cursor.value = $("worst").value;
    move();
  };
  move();
}

function show() {
  const e = current();
  put("eventLabel", `Cycle ${e.cycle} · ${e.usable ? "Included" : "Excluded"}`);
  put("status", cap(e.status));
  put(
    "middle",
    e.timing
      ? `JD ${date(e.timing.jd)} ± ${fmt(e.timing.sigma_days * 1440)} min`
      : `Trial JD ${date(e.expected)}`,
  );
  $("review").hidden = !e.fit;
  $("empty").hidden = !!e.fit;
  $("times").hidden = !e.contacts;
  $("facts").replaceChildren();
  if (!e.fit) {
    put(
      "empty",
      "Too few continuous exposures for a profile. Choose another cycle to compare coverage.",
    );
    put("caution", "No timing or depth contributed.");
    return;
  }
  const c = e.contacts;
  if (c) {
    fact("Input depth", depth(e.depth.input));
    if (e.depth.host) fact("Host estimate", depth(e.depth.host));
    for (const [term, key] of [
      ["Total", "total"],
      ["Ingress", "ingress"],
      ["Flat", "flat"],
      ["Egress", "egress"],
    ]) {
      const v = c[key];
      fact(term, v ? result(v.hours, v.error_h, "h", 3) : "Unresolved");
    }
    fact("Weight", fmt(100 * e.influence.share, 1) + "%");
    $("positions").replaceChildren();
    note(
      "positions",
      `Cycle ${e.cycle} · ${c.triangle ? "Triangular limit" : e.fit.asymmetric ? "Unequal sides" : "Symmetric slopes"} · JD TDB with one conditional standard error.`,
    );
    c.times.forEach((r, i) => {
      if (r)
        note(
          "positions",
          `${["I", "II", "III", "IV"][i]} · ${date(r.jd)} ± ${fmt(r.error_h * 60)} min`,
        );
    });
    if (!c.flat)
      note(
        "positions",
        "No distinct inner contacts resolved. Slope durations describe the fitted shape.",
      );
    if (c.apex)
      note(
        "positions",
        `Fitted apex · ${date(c.apex.jd)} ± ${fmt(c.apex.error_h * 60)} min`,
      );
    note(
      "positions",
      `Local S/N ${fmt(e.snr)} · Error factor ${fmt(e.noise.factor)}. The shape may be consistent with more than one physical geometry.`,
    );
  }
  fact("Before / in / after", e.support.join(" / "));
  put(
    "caution",
    `${e.usable ? "Conditional errors" : "Diagnostic fit only"} · noise factor ${fmt(e.noise.factor)} · lag one ${fmt(e.noise.lags[0])} local / ${fmt(e.noise.visit_lag)} visit.`,
  );
  $("trials").replaceChildren();
  note(
    "trials",
    `Cycle ${e.cycle}. Compare egress minus ingress after freeing the centre and changing the exposure model. Skew is the fitted side imbalance. A shifted centre can create apparent asymmetry.`,
  );
  for (const trial of e.symmetry.comparisons) {
    const m = trial.mirror;
    title("trials", cap(trial.label) + (trial.converged ? "" : " · unsettled"));
    note(
      "trials",
      `Offset ${fmt(trial.offset_h * 60)} min · Side difference ${fmt(trial.difference_h * 60)} min · Skew ${fmt(trial.skew, 4)} · χ² ${fmt(trial.chi2)}`,
    );
    note(
      "trials",
      m.slope_ppm_h == null
        ? "Insufficient pairs"
        : `${m.pairs} mirrored pairs · Residual slope ${fmt(m.slope_ppm_h)} ppm/h · Loss skewness ${fmt(m.skewness, 4)}`,
    );
  }
  note(
    "trials",
    `Free skew standard error ${fmt(e.symmetry.skew_error, 4)} · Improvement over symmetric fit ${fmt(e.symmetry.delta_chi2)} in χ². These comparisons are conditional on the local baseline.`,
  );
  $("alternative").replaceChildren();
  e.alternatives.forEach((r, i) => optionFor("alternative", cap(r.kind), i));
  $("alternative").value = e.alternatives.findIndex(
    (r) => r.kind === "transit",
  );
  $("alternative").onchange = inspect;
  $("worst").replaceChildren();
  optionFor("worst", "Other exposure", "");
  $("worst").firstChild.disabled = true;
  e.largest.forEach((i, k) =>
    optionFor(
      "worst",
      `${k + 1} · ${fmt(e.residuals[i - e.start])} σ · ${rows[i].cadence}`,
      i - e.start,
    ),
  );
  $("cursor").max = e.count - 1;
  $("cursor").value = e.largest[0] - e.start;
  inspect();
}
if (events.length) {
  $("local").hidden = false;
  events.forEach((e, i) =>
    optionFor("event", `${e.cycle} · ${cap(e.status)}`, i),
  );
  $("event").onchange = show;
  const ranked = events.filter((v) => v.fit);
  if (ranked.length) {
    const score = (v) => Math.abs(v.residuals[v.largest[0] - v.start]);
    const biggest = ranked.reduce((a, b) => (score(a) >= score(b) ? a : b));
    $("largest").onclick = () => {
      $("event").selectedIndex = events.indexOf(biggest);
      show();
    };
    $("event").selectedIndex = events.indexOf(
      events.find((v) => v.usable) || ranked[0],
    );
  }
  show();
}
const modes = clock.primary ? [clock.primary, ...clock.alternatives] : [];
const supported = events.filter((v) => v.usable);
function offsets() {
  const m = modes[$("mode").selectedIndex];
  const selected = $("residual").selectedIndex;
  const { svg, w, h } = plot("oc");
  const a = m.residuals;
  const errors = supported.map((e) => e.timing.sigma_days * 1440);
  const range = Math.max(
    0.01,
    ...a.map((v, i) => Math.abs(v.minutes) + errors[i]),
  );
  const x = (c) =>
    59 + ((w - 91) * (c - a[0].cycle)) / (a.at(-1).cycle - a[0].cycle);
  const y = (v) => h / 2 - (v * (h / 2 - 43)) / range;
  label(svg, 0, 15, "Observed − calculated · min");
  label(svg, w - 3, h - 6, "Cycle", "end");
  for (const v of [-range, 0, range]) {
    line(svg, `M55 ${y(v)}H${w - 24}`, v === 0 ? muted : "var(--line)");
    label(svg, 50, y(v) + 4, axis(v, range < 1 ? 2 : 1), "end");
  }
  let prev = -Infinity;
  a.forEach((r, i) => {
    const pos = x(r.cycle);
    line(
      svg,
      `M${pos} ${y(r.minutes - errors[i])}V${y(r.minutes + errors[i])}`,
      blue,
      1.7,
    );
    point(svg, pos, y(r.minutes), 3, blue);
    if (selected === i) point(svg, pos, y(r.minutes), 7, "none", amber);
    if (pos - prev > Math.max(41, String(r.cycle).length * 9)) {
      label(svg, pos, h - 22, r.cycle, pos > w - 54 ? "end" : "middle");
      prev = pos;
    }
  });
  const v = a[selected];
  put(
    "timing",
    `Input cycle ${supported[selected].cycle} · ${result(v.minutes, errors[selected], "min")} · ${fmt(v.z)} σ`,
  );
  svg.onclick = (ev) => {
    $("residual").selectedIndex = nearest(
      a.map((r) => x(r.cycle)),
      ev.clientX - svg.getBoundingClientRect().left,
    );
    offsets();
  };
}
function orbit() {
  const m = modes[$("mode").selectedIndex];
  put("periodValue", result(m.period_days, m.sigma_days, "d", 8));
  put(
    "reference",
    `Reference cycle ${m.pivot} · JD ${date(m.epoch)} ± ${fmt(Math.sqrt(m.covariance_days2[0][0]) * 1440)} min · χ² ${fmt(m.chi2)} · ${m.dof} dof`,
  );
  put(
    "warning",
    cap(m.status) +
      " · Conditional on cycle assignments. Gaps and missing transits require separate checks.",
  );
  put("outlook", m.future.length ? "Next midpoints" : "Forecast withheld");
  $("interval").hidden = !m.future.length;
  $("forecast").replaceChildren();
  for (const p of m.future)
    append(
      "forecast",
      "li",
      `${date(p.midpoint)} ± ${fmt(p.sigma_days * 2880)} min`,
    );
  const prior = $("residual").selectedIndex;
  $("residual").replaceChildren();
  m.cycles.forEach((v, i) => optionFor("residual", "Cycle " + v, i));
  $("residual").selectedIndex = Math.max(0, prior);
  offsets();
}
put(
  "origin",
  modes.length
    ? `${count(modes.length, "assignment")} · Trial ${d.trial.period_days} d · Bars show one timing error${clock.truncated ? " · Limited cycle range" : ""}`
    : cap(clock.status),
);
if (modes.length) {
  $("aliases").hidden = $("period").hidden = false;
  modes.forEach((v, i) =>
    optionFor(
      "mode",
      `${v.cycles.at(-1) - v.cycles[0]} · ${i ? "Alternative" : "Trial"} · ${fmt(v.period_days, 6)} d`,
      i,
    ),
  );
  $("trace").onclick = () => {
    const previous = [
      $("event").selectedIndex,
      $("alternative").selectedIndex,
      $("cursor").value,
    ];
    $("event").selectedIndex = events.indexOf(
      supported[$("residual").selectedIndex],
    );
    show();
    $("back").hidden = false;
    $("event").focus();
    $("back").onclick = () => {
      $("event").selectedIndex = previous[0];
      show();
      if (current().fit) {
        $("alternative").selectedIndex = previous[1];
        $("cursor").value = previous[2];
        inspect();
      }
      $("back").hidden = true;
      $("trace").focus();
    };
  };
  $("mode").onchange = orbit;
  $("residual").onchange = offsets;
  orbit();
}
let priorWidth;
new ResizeObserver(([entry]) => {
  if (priorWidth === entry.contentRect.width) return;
  priorWidth = entry.contentRect.width;
  if (events.length) inspect();
  if (modes.length) offsets();
}).observe(document.querySelector("main"));
