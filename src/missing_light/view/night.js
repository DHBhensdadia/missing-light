"use strict";
const $ = (id) => document.getElementById(id),
  data = JSON.parse($("data").textContent),
  visits = data.visits;
let active = 0,
  page = "night";
const cursor = new Map(),
  narrow = matchMedia("(max-width: 600px)");
function el(tag, txt = "", cls = "") {
  const n = document.createElement(tag);
  n.textContent = txt;
  if (cls) n.className = cls;
  return n;
}
function facts(pairs) {
  const list = el("dl", "", "facts");
  for (const [title, value] of pairs) {
    const row = el("div");
    row.append(el("dt", title), el("dd", value ?? "—"));
    list.append(row);
  }
  return list;
}
const num = (x, n = 1) => (x == null ? "—" : x.toFixed(n)),
  mins = (x) => num(x) + " min",
  deg = (x) => num(x) + "°",
  ppm = (x) => num(x) + " ppm";
const compact = (s) => s.replace("T", " ").replace(/\.\d{3}/, " ");

const hhmm = (s) => s.slice(11, 16);
function action(name, fn) {
  const b = el("button", name);
  b.onclick = fn;
  return b;
}
function mark(root, tag, attrs, label = "") {
  const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  n.textContent = label;
  root.append(n);
  return n;
}
const color = (k) => "var(--" + k + ")";
function line(g, x, y, u, z, stroke = "border", dash = "", width = 1) {
  return mark(g, "line", {
    x1: x,
    x2: u,
    y1: y,
    y2: z,
    stroke: color(stroke),
    "stroke-width": width,
    "stroke-dasharray": dash,
  });
}
function rect(g, x, y, w, h, fill, opacity = 1) {
  return mark(g, "rect", {
    x,
    y,
    width: Math.max(0, w),
    height: h,
    fill,
    opacity,
  });
}
function graphic(root, W, H, label) {
  let svg = mark(root, "svg", {
    viewBox: "0 0 " + W + " " + H,
    role: "img",
    "aria-label": label,
  });
  return svg;
}
function graph(v, site) {
  const host = $("dome");
  host.replaceChildren();
  const W = narrow.matches ? 354 : 816,
    H = narrow.matches ? 334 : 352,
    L = narrow.matches ? 72 : 90,
    R = W - 8,
    top = 12,
    h = H - 147;
  const N = v.local.length - 1,
    x = (i) => L + ((R - L) * i) / N,
    from = (t) => x(t - v.grid_start),
    y = (a) => top + (h * (90 - a)) / 90;
  const [alt, sun, moon, dist] = v.sky,
    I = v.intervals;
  const svg = graphic(
    host,
    W,
    H,
    "Target altitude, site time, required baselines, timing envelope and usable intervals. Read exact times below.",
  );
  const defs = mark(svg, "defs", {}),
    grad = mark(defs, "linearGradient", { id: "twilight" });
  const pattern = mark(defs, "pattern", {
    id: "stripes",
    patternUnits: "userSpaceOnUse",
    width: 6,
    height: 6,
  });
  line(pattern, 0, 6, 6, 0, "border");
  for (let k = 0; k <= 32; k++) {
    const t = Math.max(
      0,
      Math.min(1, (sun[Math.round((k * N) / 32)] + 22) / 24),
    );
    const blend = Math.max(0, Math.min(1, (t - 0.23) / 0.6));
    mark(grad, "stop", {
      offset: k / 32,
      "stop-color":
        "rgb(" +
        Math.round(83 + 147 * blend) +
        "," +
        Math.round(121 + 28 * blend) +
        "," +
        Math.round(165 - 76 * blend) +
        ")",
      "stop-opacity": 0.02 + 0.33 * t,
    });
  }
  rect(svg, L, top, R - L, h, color("surface"));
  rect(svg, L, top, R - L, h, "url(#twilight)").setAttribute(
    "class",
    "ambient",
  );
  const glow = mark(defs, "radialGradient", { id: "halo" });
  mark(glow, "stop", {
    offset: 0,
    "stop-color": color("data"),
    "stop-opacity": 0.3,
  });
  mark(glow, "stop", {
    offset: 1,
    "stop-color": color("data"),
    "stop-opacity": 0,
  });
  const glowSpot = mark(svg, "circle", {
    r: 45,
    fill: "url(#halo)",
    id: "glow",
    class: "ambient",
  });
  const txt = (a, b, t, anchor = "end") =>
    mark(svg, "text", { x: a, y: b, "text-anchor": anchor }, t);
  for (let d of [0, 30, 60, 90]) {
    line(svg, L, y(d), R, y(d), "line");
    txt(L - 10, y(d) + 4, d + "°");
  }
  const drawRange = (pair, b, ht, c, opacity = 1) =>
    rect(svg, from(pair[0]), b, from(pair[1]) - from(pair[0]), ht, c, opacity);
  drawRange(I.transit, top, h, color("data"), 0.09);
  line(svg, L, y(site.alt_min), R, y(site.alt_min), "border", "5 5", 1.3);
  const path = alt
    .map(
      (a, i) =>
        (i === 0 ? "M" : "L") + num(x(i), 2) + " " + num(y(Math.max(0, a)), 2),
    )
    .join(" ");
  if (Math.max(...alt) > 0) {
    const clip = mark(defs, "clipPath", { id: "above" });
    rect(clip, L, top, R - L, h, "white");
    mark(svg, "path", {
      d: alt.every((a) => a >= 0)
        ? path
        : alt
            .map((a, i) => (i === 0 ? "M" : "L") + x(i) + " " + y(a))
            .join(" "),
      fill: "none",
      stroke: color("data"),
      "stroke-width": 2.65,
      "clip-path": "url(#above)",
    });
  } else txt((L + R) / 2, y(52), "Below horizon", "middle");
  const n = narrow.matches ? 2 : 4;
  for (let i = 0; i <= n; i++) {
    const k = Math.round((i * N) / n);
    txt(
      x(k),
      y(0) + 22,
      hhmm(v.local[k]),
      !i ? "start" : i === n ? "end" : "middle",
    );
  }
  txt(L - 10, y(0) + 22, "Local");
  const first = y(0) + 43;
  for (const [i, name] of ["Visit", "Envelope", "Access"].entries()) {
    const t = first + i * 30;
    txt(L - 10, t + 5, name);
    line(svg, L, t, R, t, "line");
  }
  drawRange(I.nominal, first - 3, 6, color("border"));
  drawRange(I.transit, first - 7, 14, color("data"));
  drawRange(I.envelope, first + 25, 10, color("accent"), 0.36);
  for (const range of [I.ingress, I.egress])
    drawRange(range, first + 23, 14, color("accent"), 0.9);
  for (const p of v.segments) {
    const blocked = p.reasons.length > 0;
    drawRange(
      [p.start, p.end],
      first + 54,
      12,
      blocked ? "url(#stripes)" : color("data"),
    );
  }
  const hair = line(svg, 0, top, 0, first + 69, "ink", "2 4"),
    dot = mark(svg, "circle", {
      r: 4.4,
      stroke: color("base"),
      "stroke-width": 2,
      fill: color("ink"),
    });
  const range = $("probeTime");
  range.style.marginLeft = "calc(" + (100 * L) / W + "% - 7px)";
  range.style.width = "calc(" + (100 * (R - L)) / W + "% + 14px)";
  range.max = N;
  range.value = cursor.get(active) ?? -v.grid_start;
  function update() {
    const i = Number(range.value),
      a = alt[i],
      t = i + v.grid_start;
    cursor.set(active, i);
    hair.setAttribute("transform", "translate(" + x(i) + " 0)");
    for (const obj of [dot, glowSpot]) {
      obj.setAttribute("cx", x(i));
      obj.setAttribute("cy", y(a));
      obj.setAttribute("visibility", a >= 0 ? "visible" : "hidden");
    }
    glowSpot.style.opacity = $("still").checked
      ? "0"
      : String(0.26 + 0.7 * Math.min(1, Math.max(0, (sun[i] + 32) / 28)));
    const segment =
      v.segments.find((r) => t >= r.start && t < r.end) ?? v.segments.at(-1);
    const status = segment.reasons.join(" · ") || "Within limits";
    $("instant").textContent = compact(v.local[i]);
    $("zone").textContent = v.local[i].slice(0, 10) + " · " + site.zone;
    $("access").textContent = status;
    $("angle").textContent =
      "Target " +
      deg(a) +
      " · Sun " +
      deg(sun[i]) +
      " · Moon " +
      deg(moon[i]) +
      " · Separation " +
      deg(dist[i]);
    range.setAttribute(
      "aria-valuetext",
      [$("instant").textContent, status, $("angle").textContent].join(". "),
    );
  }
  range.oninput = update;
  $("still").onchange = () => {
    document.documentElement.classList.toggle("still", $("still").checked);
    update();
  };
  svg.onclick = (e) => {
    const r = svg.getBoundingClientRect();
    range.value = Math.round(
      (N * (((e.clientX - r.left) / r.width) * W - L)) / (R - L),
    );
    update();
  };
  const jump = (title, t) =>
    action(title, () => {
      range.value = Math.round(t - v.grid_start);
      update();
      range.focus({ preventScroll: true });
    });
  $("jumps").replaceChildren(
    jump("Visit start", I.nominal[0]),
    jump("Ingress", I.transit[0]),
    jump("Centre", 0),
    jump("Egress", I.transit[1]),
    jump("Visit end", I.nominal[1]),
  );
  update();
}
function timeBlock(title, pair) {
  const p = el("p", "", "stamp");
  p.append(el("strong", title));
  for (const stamp of pair) {
    const t = el("time", compact(stamp.local));
    t.dateTime = stamp.utc;
    p.append(t, el("span", stamp.utc.replace("T", " "), "meta"));
  }
  return p;
}
function ledger(v, s) {
  const box = $("ledger");
  box.replaceChildren(el("h2", "Visit coverage"));
  if (!v.mid) {
    box.append(el("p", v.reason, "subnote"));
    return;
  }
  const c = v.coverage;
  box.append(
    el("p", "Usable / requested · minutes", "meta"),
    facts(
      [
        ["Before", "before"],
        ["Transit", "transit"],
        ["After", "after"],
        ["With uncertainty", "envelope"],
      ].map(([title, k]) => [
        title,
        num(c[k].usable_min) + " / " + num(c[k].total_min),
      ]),
    ),
  );
  for (const [k, title] of [
    ["before", "Early baseline"],
    ["transit", "Transit"],
    ["after", "Late baseline"],
  ]) {
    const p = c[k];
    if (p.lost_min > 1e-6)
      box.append(
        el(
          "p",
          title +
            " loses " +
            mins(p.lost_min) +
            " · " +
            p.reasons.join(" and "),
          "subnote",
        ),
      );
  }
  if (v.over_limit)
    box.append(
      el(
        "p",
        "The envelope exceeds the " + mins(s.max_visit_min) + " budget.",
        "highlight",
      ),
    );
  if (v.timing_exceeds_slot)
    box.append(
      el("p", "Timing spread reaches the available interval.", "highlight"),
    );
  if (v.status === "Nominal visit only" && c.envelope.lost_min > 0)
    box.append(
      el(
        "p",
        "Allowing for uncertainty loses " +
          mins(c.envelope.lost_min) +
          " · " +
          c.envelope.reasons.join(" and "),
        "subnote",
      ),
    );
  box.append(
    el("h3", "At the observatory"),
    el("p", compact(v.mid.local), "reading"),
    el("p", v.mid.utc + " · Centre", "meta"),
  );
  const limits = el("details");
  limits.append(el("summary", "Exact intervals and limits"));
  for (const [k, name] of [
    ["nominal", "Padded visit"],
    ["transit", "Transit"],
    ["envelope", "Full envelope"],
  ])
    limits.append(timeBlock(name, v.boundaries[k]));
  for (const part of v.segments)
    limits.append(
      timeBlock(part.reasons.join(" · ") || "Within limits", [
        part.opens,
        part.closes,
      ]),
    );
  box.append(
    limits,
    el(
      "p",
      "Altitude ≥ " +
        deg(s.alt_min) +
        " · Sun ≤ " +
        deg(s.sun_max) +
        " · Moon separation ≥ " +
        deg(s.moon_min) +
        " when up.",
      "meta",
    ),
  );
  if (v.predicted_orientation)
    box.append(el("p", "Uses predicted Earth orientation.", "highlight"));
}
function pair(title) {
  const host = $("detailsNight"),
    spread = el("div", "", "spread"),
    a = el("div"),
    b = el("div");
  host.replaceChildren(spread);
  spread.append(a, b);
  a.append(el("h2", title));
  return [a, b];
}
function timing(v, w) {
  const [a, b] = pair("Forecast at the barycentre");
  a.append(
    el("p", w.model + " · " + w.method, "highlight"),
    facts([
      ["Cycle / pivot", w.cycle + " / " + w.pivot],
      ["Centre · BJD TDB", w.bjd_tdb],
      ["Period at cycle", num(w.period_days, 8) + " d"],
      ["Duration", mins(w.duration_min)],
      ["Centre σ", mins(w.sigma_min)],
      ["95% centre span", mins(w.span_min)],
      ["Draws", w.sample_count ?? "Analytic"],
    ]),
  );
  if (w.covariance_days2) {
    const when = (cycle) =>
      cycle == null ? "Beyond cycle 1,000,000" : "Cycle " + cycle;
    a.append(
      el("h3", "When to revisit the clock"),
      facts([
        ["Span reaches duration", when(w.duration_threshold_cycle)],
        [
          "Span reaches " +
            mins(data.sites[v.observatory].max_visit_min) +
            " budget",
          when(v.budget_threshold_cycle),
        ],
      ]),
      el(
        "p",
        "First cycle at or after this visit where the model’s 95% timing span reaches each limit. A full visit needs additional time for the transit and baseline.",
        "meta",
      ),
    );
  }
  for (let msg of w.warnings) a.append(el("p", msg, "subnote"));
  const check = data.later.find(
    (o) => o.model === w.model && o.cycle === w.cycle,
  );
  if (check)
    a.append(
      el("h3", "Later measurement"),
      el("p", check.bjd_tdb + " BJD TDB · ±" + mins(check.sigma_min)),
      el(
        "p",
        "Observed minus predicted " +
          mins(check.delta_min) +
          " · " +
          (check.inside ? "Inside" : "Outside") +
          " the centre interval",
        "highlight",
      ),
      el(
        "p",
        "Combined timing error " +
          mins(check.combined_sigma_min) +
          ". Later centres never update this prediction.",
        "meta",
      ),
    );
  b.append(
    el("h2", "Contact bounds"),
    el("p", "Minutes from predicted centre · BJD TDB", "meta"),
    facts(
      [
        ["Ingress", "ingress_min"],
        ["Centre", "centre_min"],
        ["Egress", "egress_min"],
        ["Padded envelope", "visit_min"],
      ].map(([title, k]) => [title, w[k].map((x) => num(x)).join(" to ")]),
    ),
  );
  b.append(
    el(
      "p",
      "The envelope uses the early 1.25% ingress and late 98.75% egress bounds, plus the requested baselines. Timing uncertainty is conditional on this model. Compare competing cycle counts separately.",
      "meta",
    ),
  );
  if (v.mid)
    for (const [k, title] of [
      ["ingress", "Site ingress interval"],
      ["egress", "Site egress interval"],
    ])
      b.append(timeBlock(title, v.boundaries[k]));
  a.append(
    el("h3", "Provenance"),
    el("p", "Plan SHA-256 · " + data.sha256, "small"),
  );
  if (data.case_sha256)
    a.append(el("p", "Case SHA-256 · " + data.case_sha256, "small"));
  a.append(
    el(
      "p",
      Object.entries(data.software)
        .map((e) => e.join(" "))
        .join(" · "),
      "meta",
    ),
  );
}

function noise(v, s) {
  const [a, b] = pair("Depth precision"),
    p = v.precision,
    c = s.instrument;
  a.append(el("p", p.status, "highlight"));
  if (!c) {
    b.append(
      el(
        "p",
        "Supply an instrument and comparison magnitudes in the plan to estimate precision.",
      ),
    );
    return;
  }
  if (p.depth_error_ppm != null)
    a.append(
      facts([
        ["Expected loss", ppm(data.depth_ppm)],
        ["Planning error", ppm(p.depth_error_ppm)],
        ["Depth / error", num(p.depth_snr, 2)],
        ["Independent noise", ppm(p.white_ppm)],
        ["Median per frame", ppm(p.per_frame_ppm)],
        [
          "Target / ensemble",
          num(p.target_ppm) + " / " + ppm(p.comparison_ppm),
        ],
        ["Target scintillation", ppm(p.scintillation_ppm)],
      ]),
    );
  if (p.counts)
    a.append(
      el("h3", "Complete integrations"),
      el(
        "p",
        p.complete +
          " of " +
          p.planned +
          " · " +
          p.counts.join(" / ") +
          " entirely before, inside and after.",
      ),
    );
  if (p.peak_e)
    a.append(
      facts([
        ["Target peak", num(p.peak_e[0], 0) + " e⁻"],
        ["Linearity limit", num(p.linear_e, 0) + " e⁻"],
        ["Usable comparisons", p.references + " / " + c.comparisons.length],
        ["Rejected comparison IDs", p.rejected.join(", ") || "None"],
      ]),
    );
  b.append(
    el("h2", "Observing setup"),
    el(
      "p",
      c.band +
        " · " +
        c.diameter_m +
        " m aperture · " +
        c.mag +
        " mag · " +
        c.exposure_s +
        " s exposure + " +
        c.overhead_s +
        " s overhead",
    ),
  );
  const h = p.history;
  if (h) {
    b.append(el("h3", h.status));
    if (h.source)
      b.append(
        el("p", h.source),
        el("p", h.blocks + " matched blocks · " + h.excluded + " with gaps"),
      );
    if (h.rms_ppm != null)
      b.append(
        facts([
          ["Historical RMS", ppm(h.rms_ppm)],
          ["Mean apparent depth", ppm(h.mean_ppm)],
          ["Independent equivalent", ppm(h.independent_ppm)],
          ["RMS / independent", num(h.ratio, 2)],
        ]),
      );
    b.append(
      el(
        "p",
        "The larger of the model error and matched historical RMS sets the planning error. Without comparable history, only the independent model is available.",
      ),
    );
  }
  b.append(
    el(
      "p",
      "Conditional on the nominal transit and complete exposures within the limits. The fitted baseline includes a slope. Cloud, changing throughput, blending and timing drift can reduce sensitivity.",
      "meta",
    ),
  );
}
function compare() {
  const root = $("detailsNight");
  root.replaceChildren(
    el("h2", "Compare visits"),
    el(
      "p",
      "Aligned at the predicted centre · common scale. Upper line shows the envelope and the transit. Lower line shows usable time. Select a visit to inspect it.",
      "meta",
    ),
  );
  const radius = Math.max(
    ...visits.map((v) =>
      v.mid ? Math.max(...v.intervals.envelope.map(Math.abs)) + 15 : 1,
    ),
  );
  root.append(
    el("p", "Common extent · ±" + mins(radius) + " from centre", "reading"),
  );
  const x = (t) => 250 + (250 * t) / radius;
  for (const [i, v] of visits.entries()) {
    const w = data.windows[v.window];
    const row = action("", () => {
      active = i;
      page = "night";
      render();
      $("night").focus();
    });
    row.className = "choice";
    if (active === i) row.setAttribute("aria-current", "true");
    const left = el("span"),
      right = el("span");
    left.append(
      el("strong", v.site),
      el("span", w.model + " · " + w.cycle, "meta"),
    );
    right.append(
      el("strong", v.status),
      el("span", v.mid ? compact(v.mid.local) : v.reason, "meta"),
    );
    row.append(left);
    const g = graphic(
      row,
      500,
      35,
      "Timing and access, within ±" + mins(radius),
    );
    if (v.mid) {
      const stripe = (a, b, t, h, c) =>
        rect(g, x(a), t, x(b) - x(a), h, color(c));
      stripe(...v.intervals.envelope, 6, 4, "accent");
      stripe(...v.intervals.transit, 2, 12, "data");
      line(g, 0, 25, 500, 25, "border");
      for (const p of v.segments)
        if (!p.reasons.length)
          stripe(
            Math.max(-radius, p.start),
            Math.min(radius, p.end),
            21,
            8,
            "data",
          );
      line(g, 250, 0, 250, 35, "ink", "3 2");
    }
    row.append(right);
    root.append(row);
  }
}
function render() {
  const v = visits[active],
    w = data.windows[v.window],
    s = data.sites[v.observatory];
  $("visit").selectedIndex = active;
  $("prev").disabled = active === 0;
  $("next").disabled = active === visits.length - 1;
  $("caption").textContent = w.model + " · Cycle " + w.cycle + " · " + v.site;
  $("status").textContent = v.status;
  $("summary").textContent =
    (w.stale ? "Stale timing · " : "") +
    "95% timing span " +
    mins(w.span_min) +
    " · " +
    mins(w.duration_min) +
    " transit";
  for (const name of ["night", "clock", "noise", "all"])
    $(name).setAttribute("aria-pressed", page === name);
  $("scene").hidden = page !== "night";
  $("detailsNight").hidden = page === "night";
  if (page === "all") compare();
  if (page === "clock") timing(v, w);
  if (page === "noise") noise(v, s);
  if (page === "night") {
    $("visual").hidden = !v.mid;
    if (v.mid) {
      $("zone").textContent = v.mid.local.slice(0, 10) + " · " + s.zone;
      graph(v, s);
    }
    ledger(v, s);
    for (const msg of w.warnings) $("ledger").append(el("p", msg, "highlight"));
  }
}
$("title").textContent = data.target;
document.title = data.target + " · Follow-up visits";
$("kind").textContent = "Transit planning · " + data.kind;
$("source").textContent = "Plan " + data.sha256.slice(0, 12);
for (const [i, v] of visits.entries()) {
  const w = data.windows[v.window];
  $("visit").add(new Option(v.site + " · " + w.model + " · " + w.cycle, i));
}
for (const name of ["night", "clock", "noise", "all"])
  $(name).onclick = () => {
    page = name;
    render();
  };
$("visit").onchange = () => {
  active = $("visit").selectedIndex;
  render();
};
$("prev").onclick = () => {
  active--;
  render();
};
$("next").onclick = () => {
  active++;
  render();
};
$("theme").onchange = () => {
  document.documentElement.dataset.theme = $("theme").value;
};
$("reset").onclick = () => {
  active = 0;
  cursor.clear();
  page = "night";
  render();
};
narrow.addEventListener("change", () => {
  if (page === "night") render();
});
render();
