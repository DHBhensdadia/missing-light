"use strict";
const el = (id) => document.getElementById(id);
const {
  record: r,
  analysis,
  answers,
  checksum,
} = JSON.parse(el("data").textContent);
const chosen = (id) => el(id).value,
  write = (id, value) => (el(id).textContent = value);
const node = (tag, value = "") => {
  const e = document.createElement(tag);
  e.textContent = value;
  return e;
};
const dec = (x, n = 3) => (x == null ? "—" : x.toFixed(n));
const pct = (x) => (x == null ? "—" : dec(100 * x, 1) + "%");
const diff = (x) => (x > 0 ? "+" : "") + dec(x * 100, 1) + " pp";
const interval = (v, f = pct) =>
  v ? v.map((x) => f(x)).join(" to ") : "unavailable";
const names = {
  box: "Box",
  disk: "Limb darkening",
  tree: "Flux tree",
  neural: "Flux network",
  pixels: "Tree + pixels",
  repeat: "Tree + repeat",
  resolved: "Tree + resolved",
};
const options = (id, items) => {
  el(id).replaceChildren(...items.map(([v, label]) => new Option(label, v)));
};
function facts(id, data) {
  el(id).replaceChildren(
    ...data.map(([k, v]) => {
      const div = node("div");
      div.append(node("dt", k), node("dd", v));
      return div;
    }),
  );
}
function table(title, cols, rows) {
  const t = node("table");
  t.createCaption().textContent = title;
  const head = t.createTHead().insertRow();
  for (const c of cols) head.append(node("th", c));
  const body = t.createTBody();
  for (const row of rows) {
    const tr = body.insertRow();
    row.forEach((v, i) => tr.append(node(i ? "td" : "th", v)));
  }
  return t;
}
function track(label, value, current = false) {
  const line = node("div"),
    rail = node("i");
  line.className = "track" + (current ? " chosen" : "");
  if (value != null) {
    const mark = node("em");
    mark.style.left = value * 100 + "%";
    if (value >= 0.5) mark.className = "high";
    rail.append(mark);
  }
  line.append(node("span", label), rail, node("b", dec(value)));
  return line;
}
function element(parent, tag, attrs, value = "") {
  const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [a, v] of Object.entries(attrs)) n.setAttribute(a, v);
  n.textContent = value;
  parent.append(n);
  return n;
}
function canvas(id, label, h) {
  el(id).replaceChildren();
  return element(el(id), "svg", {
    viewBox: "0 0 470 " + h,
    role: "img",
    "aria-label": label,
  });
}
function profile(row) {
  const data = row.flux.loss_ppm,
    valid = data.filter((x) => x !== null);
  if (!valid.length) {
    write("profile", "All time bins missing.");
    return;
  }
  const lo = Math.min(...valid, 0),
    hi = Math.max(...valid, 0);
  const svg = canvas(
    "profile",
    "Measured flux losses in ppm. Time is in units of the reported duration. Gaps are missing bins.",
    145,
  );
  const y = (v) => 12 + ((v - lo) / (hi - lo || 1)) * 94;
  element(svg, "path", {
    class: "guide",
    d: "M8 " + y(0) + " H462 M235 2V113 M160 4V113 M310 4V113",
  });
  let path = "",
    move = true;
  data.forEach((v, i) => {
    if (v == null) {
      move = true;
      return;
    }
    const x = 10 + i * 15;
    path += (move ? "M" : "L") + x + " " + y(v);
    move = false;
    element(svg, "circle", { cx: x, cy: y(v), r: 2.9, fill: "var(--data)" });
  });
  element(svg, "path", { class: "trace", d: path });
  element(svg, "text", { x: 8, y: 136 }, "−1.5");
  element(
    svg,
    "text",
    { x: 235, y: 136, "text-anchor": "middle" },
    "duration units",
  );
  element(svg, "text", { x: 461, y: 136, "text-anchor": "end" }, "+1.5");
  el("profile").append(
    node(
      "p",
      valid.length +
        "/31 bins · peak loss " +
        dec(Math.max(...valid), 1) +
        " ppm · " +
        dec(row.flux.hours, 2) +
        " h",
    ),
  );
}
let row;
function comparison() {
  const k = chosen("label"),
    m = row.support.neighbors?.[k];
  el("compare").replaceChildren();
  if (!m) {
    write("match", "No eligible shape in this class.");
    return;
  }
  write(
    "match",
    m.target + " · known " + m.available + " · distance " + dec(m.distance, 2),
  );
  const labels = [
    "Period (d)",
    "Duration (h)",
    "Depth (ppm)",
    "Wing fraction",
    "Asymmetry",
    "Disk error",
  ];
  el("compare").append(
    table(
      "Δ in robust scale units · reference minus query",
      ["Feature", "Query", "Known", "Δ"],
      [
        "period_days",
        "hours",
        "depth_ppm",
        "wing_fraction",
        "asymmetry",
        "disk_error",
      ].map((f, i) => [
        labels[i],
        dec(row.fit.summary[f], i === 2 ? 0 : 3),
        dec(m.values[f], i === 2 ? 0 : 3),
        dec(m.differences[f], 2),
      ]),
    ),
  );
}
function sweep() {
  const v = Number(chosen("offset")),
    pts = row.sweep
      .filter((p) => p.level === 0 || p.axis === chosen("axis"))
      .sort((a, b) => a.level - b.level);
  const p = pts.find((q) => q.level === v);
  if (!p) return;
  el("offset").setAttribute("aria-valuetext", v + " standard deviations");
  el("positions").replaceChildren(
    ...pts.map((q) =>
      track(
        q.level === 0 ? "Measured" : (q.level > 0 ? "+" : "") + q.level + " σ",
        q.score,
        q === p,
      ),
    ),
  );
  write(
    "delta",
    "(x, y) = (" +
      dec(p.x) +
      ", " +
      dec(p.y) +
      ") px · " +
      dec(p.offset, 2) +
      " σ from zero · score " +
      dec(row.scores.pixels) +
      " → " +
      dec(p.score) +
      " · Δ " +
      dec(p.delta),
  );
}
function inspect() {
  const i = Number(chosen("case"));
  row = r.cases[i];
  el("prev").disabled = i === 0;
  el("next").disabled = i === r.cases.length - 1;
  const s = row.support;
  write(
    "call",
    (s.abstain ? "Abstain" : row.decision ? "Positive" : "Negative") +
      (row.fit
        ? row.disagreement
          ? " · methods disagree"
          : " · same side of cut"
        : " · no score"),
  );
  write(
    "context",
    [
      row.target,
      row.product,
      "Sector " + row.sector,
      row.detector,
      row.stellar,
      row.domain.cadence,
      "mag " + dec(row.flux.magnitude, 2),
      pct(row.flux.contamination) + " contamination",
    ].join("  ·  "),
  );
  el("scores").replaceChildren(
    ...Object.keys(names).map((k) => track(names[k], row.scores[k])),
  );
  const shared = Object.keys(row.added).filter(
    (k) => row.added[k].shared.length,
  );
  write(
    "lineage",
    "Every method uses the same flux. " +
      (shared.length
        ? "Shared acquisitions with " + shared.join(", ") + ". "
        : "") +
      "Diamonds reach the cut. A dash means unavailable. No votes are combined.",
  );
  const details = Object.entries(row.ancestry).map(([k, v]) => [
    names[k],
    v.join(", "),
  ]);
  if (row.fit)
    for (const k of ["box", "disk"]) {
      const fit = row.fit[k];
      details.push([
        fit.kind + " · " + fit.stretch + "× duration",
        dec(fit.depth_ppm, 1) + " ± " + dec(fit.error_ppm, 1) + " ppm",
      ]);
    }
  facts("roots", details);
  profile(row);
  write(
    "distance",
    s.reason ||
      "Fifth neighbour " +
        dec(s.distance) +
        " · limit " +
        dec(r.limit) +
        (s.abstain ? " · outside support" : " · within support"),
  );
  write(
    "drivers",
    s.contributions
      ? "Largest mean squared differences · " +
          Object.entries(s.contributions)
            .sort((a, b) => b[1] - a[1])
            .slice(0, 3)
            .map(([k, v]) => k.replaceAll("_", " ") + " " + dec(v, 2))
            .join(" · ")
      : "",
  );
  const a = answers?.by_id[row.id];
  write(
    "verdict",
    a
      ? [a.available, a.basis, a.label, a.source].join(" · ")
      : answers
        ? "No follow-up recorded"
        : "Outcomes sealed · scores only",
  );
  const pairs = Object.entries(row.matched);
  const callScore = (value) => dec(value) + (value >= 0.5 ? " +" : " −");
  el("matched").replaceChildren();
  if (pairs.length)
    el("matched").append(
      table(
        "Same training stars within each row · scores and calls before abstention",
        ["Source", "Stars", "Tree", "Network", "Added"],
        pairs.map(([k, m]) => [
          k,
          r.arms[k].trained,
          callScore(m.tree),
          callScore(m.neural),
          callScore(m[k]),
        ]),
      ),
    );
  comparison();
  el("experiment").hidden = !row.sweep.length;
  write(
    "sensitivity",
    row.sweep.length
      ? "Move along the conditional mean of the other coordinate · ρ " +
          dec(row.pixels.rho, 2)
      : !row.fit
        ? "Needs a supported profile."
        : !row.pixels
          ? "No offset with covariance supplied."
          : r.arms.pixels.reason,
  );
  el("offset").value = 0;
  sweep();
}
let group, points;
const risk = (q) =>
  q.known
    ? q.errors +
      " errors / " +
      q.known +
      " evaluated · " +
      pct(q.risk) +
      " risk"
    : "No evaluated calls";
function plot() {
  const p = points[Number(chosen("step"))];
  el("step").setAttribute(
    "aria-valuetext",
    pct(p.coverage) + " of all systems",
  );
  write(
    "point",
    p.accepted +
      " / " +
      group.n +
      " accepted · " +
      pct(p.coverage) +
      " coverage · " +
      risk(p),
  );
  write(
    "range",
    "Wilson 95% · " +
      interval(p.interval) +
      " · possible risk including unknowns " +
      interval(p.bounds) +
      (p.limit == null
        ? ""
        : " · " +
          (chosen("order") === "support" ? "distance" : "uncertainty") +
          " ≤ " +
          dec(p.limit)),
  );
  const svg = canvas(
    "plot",
    "Risk among evaluated calls by fraction of the entire group accepted. Levels without binary outcomes are blank.",
    240,
  );
  const x = (v) => 50 + 404 * v,
    y = (v) => 195 - 180 * v;
  for (const v of [0, 0.25, 0.5, 0.75, 1]) {
    element(svg, "path", {
      class: "guide",
      d: "M50 " + y(v) + " H454 M" + x(v) + " 15 V195",
    });
    element(
      svg,
      "text",
      { x: 42, y: y(v) + 5, "text-anchor": "end" },
      v * 100 + "%",
    );
    element(
      svg,
      "text",
      { x: x(v), y: 220, "text-anchor": "middle" },
      v * 100 + "%",
    );
  }
  let path = "";
  for (const q of points)
    if (q.risk != null) {
      const u = x(q.coverage),
        v = y(q.risk);
      path += path ? "H" + u + "V" + v : "M" + u + " " + v;
      element(svg, "circle", { cx: u, cy: v, r: 2.1, fill: "var(--data)" });
    }
  element(svg, "path", { class: "trace", d: path });
  element(svg, "path", { class: "cursor", d: "M" + x(p.coverage) + " 15V195" });
  if (p.risk != null)
    element(svg, "circle", {
      cx: x(p.coverage),
      cy: y(p.risk),
      r: 5,
      fill: "var(--accent)",
    });
}
function order() {
  points = group.curves[chosen("order")];
  el("step").max = points.length - 1;
  el("step").value = Math.max(
    0,
    points.findLastIndex((p) => p.accepted <= group.policy.accepted),
  );
  el("step").disabled = points.length === 1;
  plot();
}
const paired = (q, title) =>
  title +
  " · " +
  q.fixes +
  " fixed, " +
  q.harms +
  " harmed, " +
  q.ties +
  " tied · " +
  diff(q.gain) +
  " · paired 95% " +
  interval(q.interval, diff) +
  " · exact p " +
  (q.exact_p < 0.001 ? "<0.001" : dec(q.exact_p));
function comparisonArm() {
  const k = chosen("source"),
    m = group.sources[k];
  const out = el("changes");
  out.replaceChildren();
  write("cost", "");
  if (!m) {
    write(
      "sample",
      "A proxy cannot establish incremental evidence gain. Choose independent outcomes.",
    );
    return;
  }
  write(
    "sample",
    m.n +
      " independent binary outcomes among " +
      m.eligible +
      " eligible systems · " +
      r.arms[k].trained +
      " matched training stars. Includes out-of-support scores.",
  );
  if (!m.n) {
    write("cost", r.arms[k].reason || "No matched outcomes.");
    return;
  }
  const cells = (title, c) => [title, c.tp, c.fp, c.tn, c.fn];
  out.append(
    table(
      "Calls before abstention",
      ["Method", "TP", "FP", "TN", "FN"],
      [
        cells("Tree", m.tree),
        cells("Network", m.neural.confusion),
        cells("Added", m.added.confusion),
      ],
    ),
    node("p", paired(m.neural, "Network vs tree")),
    node("p", paired(m.added, "Added vs tree")),
    node("p", paired(m.vs_neural, "Added vs network")),
  );
  write(
    "cost",
    m.shared +
      " systems share flux acquisitions · " +
      m.new_roots +
      " new acquisitions · " +
      (m.per_root == null
        ? "no per-acquisition estimate"
        : dec(m.per_root) + " net fixes per new acquisition"),
  );
  const ids = new Set(m.ids);
  const index = r.cases
    .map((c, i) => [c, i])
    .filter(
      ([c]) => ids.has(c.id) && c.matched[k].tree >= 0.5 !== c.scores[k] >= 0.5,
    );
  if (index.length) {
    const detail = node("details");
    detail.append(
      node("summary", "Inspect " + index.length + " changed calls"),
    );
    const list = node("div");
    list.className = "turn";
    for (const [c, i] of index) {
      const correct =
        c.scores[k] >= 0.5 === (answers.by_id[c.id].label === "positive");
      const b = node("button", c.id + (correct ? " · fixed" : " · harmed"));
      b.onclick = () => {
        el("case").value = i;
        inspect();
        view(false);
        el("case").focus();
      };
      list.append(b);
    }
    detail.append(list);
    out.append(detail);
  }
}
function domain() {
  const report = analysis[chosen("basis")];
  group = report.groups[Number(chosen("domain"))] || report.pooled;
  const p = group.policy;
  const set = r.cases.filter(
    (c) => !group.axis || c.domain[group.axis] === group.level,
  );
  const entries = set.map((c) => answers.by_id[c.id]).filter(Boolean);
  write(
    "follow",
    group.n +
      " systems · " +
      group.adjudicated +
      " binary outcomes on selected basis · " +
      (group.n - entries.length) +
      " without follow-up · " +
      entries.filter((a) => a.label === "ambiguous").length +
      " ambiguous · " +
      entries.filter(
        (a) => a.basis !== chosen("basis") && a.label !== "ambiguous",
      ).length +
      " binary on other basis",
  );
  write(
    "policy",
    p.accepted +
      " / " +
      group.n +
      " answered · " +
      (group.n - p.accepted) +
      " abstentions · " +
      risk(p) +
      " · Wilson 95% " +
      interval(p.interval),
  );
  facts(
    "actions",
    Object.entries(group.actions).map(([action, d]) => [
      action,
      d.known + " / " + d.total + " evaluated",
    ]),
  );
  write(
    "algorithm",
    group.model.n
      ? paired(
          group.model.neural,
          "Network vs tree on " + group.model.n + " scored controls",
        )
      : "No scored controls with binary outcomes.",
  );
  order();
  comparisonArm();
}
function basis() {
  const report = analysis[chosen("basis")];
  options("domain", [
    [-1, "All systems"],
    ...report.groups.map((g, i) => [
      i,
      g.axis + " · " + g.level + " (" + g.n + ")",
    ]),
  ]);
  const list = el("alerts");
  list.replaceChildren();
  for (const [i, g] of report.groups.entries())
    for (const k of g.alerts) {
      const model = (x) => (k === "neural" ? x.model : x.sources[k]);
      const gain = (x) => diff((k === "neural" ? x.neural : x.added).gain);
      const b = node(
        "button",
        g.axis + " · " + g.level + " · " + k + " (n=" + model(g).n + ")",
      );
      b.append(
        node("span", gain(model(report.pooled)) + " → " + gain(model(g))),
      );
      b.onclick = () => {
        el("domain").value = i;
        if (k !== "neural") el("source").value = k;
        domain();
        el("domain").focus();
      };
      list.append(b);
    }
  if (!list.childElementCount)
    write(
      "alerts",
      report.pooled.adjudicated
        ? "No reversal observed for the available comparisons."
        : "No binary outcomes on this basis.",
    );
  domain();
}
function view(cohort) {
  el("cohort").hidden = !cohort;
  el("system").hidden = cohort;
  el("single").setAttribute("aria-pressed", !cohort);
  el("population").setAttribute("aria-pressed", cohort);
}
function reset() {
  for (const id of ["case", "axis", "label", "order", "source", "basis"])
    el(id).selectedIndex = 0;
  document.querySelectorAll("details").forEach((n) => (n.open = false));
  view(false);
  inspect();
  if (analysis) basis();
}
options(
  "case",
  r.cases.map((c, i) => [
    i,
    c.id +
      (c.support.abstain ? " · abstain" : c.disagreement ? " · split" : ""),
  ]),
);
options(
  "label",
  ["positive", "negative", "ambiguous"].map((x) => [x, x]),
);
write("epoch", r.catalogue.kind + " · cutoff " + r.cutoff);
write("question", r.task);
write(
  "clock",
  r.cases.length +
    " systems · " +
    (answers ? "revealed " + answers.as_of : "scores only"),
);
write("gaps", r.catalogue.gaps.join(" "));
el("population").hidden = !analysis;
for (const [id, fn] of Object.entries({
  case: inspect,
  label: comparison,
  axis: sweep,
  order,
  domain,
  basis,
  source: comparisonArm,
}))
  el(id).onchange = fn;
el("step").oninput = plot;
el("offset").oninput = sweep;
el("single").onclick = () => view(false);
el("population").onclick = () => view(true);
el("prev").onclick = () => {
  el("case").selectedIndex--;
  inspect();
};
el("next").onclick = () => {
  el("case").selectedIndex++;
  inspect();
};
el("reset").onclick = reset;
el("theme").onchange = () => {
  const root = document.documentElement;
  root.classList.add("still");
  root.dataset.theme = chosen("theme");
  requestAnimationFrame(() =>
    requestAnimationFrame(() => root.classList.remove("still")),
  );
};
el("guide").onclick = () => {
  write("dialogTitle", "Method & source");
  el("notes").replaceChildren(
    ...[
      r.catalogue.release +
        " · available " +
        r.catalogue.available +
        " · " +
        r.catalogue.kind,
      r.trained +
        " binary training stars · " +
        r.ambiguous +
        " ambiguous references · " +
        r.excluded +
        " unusable references · seed " +
        r.seed,
      "Each positive score refers only to the stated question. The decision uses the flux tree at 0.5. Extra methods may use different training subsets. Paired comparisons retrain both flux models on exactly the same subset as the added source.",
      "Shape retrieval uses duration, period, depth, wings, asymmetry and disk residual. Support also uses magnitude, cadence, noise and contamination. The limit is the 95th percentile of training distances to five other systems.",
      "Faint means magnitude ≥12. Crowded means contamination ≥20%. Coverage includes all systems. Error risk uses only admitted binary outcomes of the chosen basis. Unknown bounds assign all remaining calls either right or wrong. Confidence orders by distance from the score cut. The curve changes no frozen calls.",
      "Accuracy changes are in percentage points. The 95% paired interval resamples whole systems and is omitted for constant differences. The two-sided exact test counts only changed calls. Small, selected subsets and multiple comparisons limit interpretation.",
      "Snapshot SHA-256 · " + r.snapshot,
      "Catalogue SHA-256 · " + r.catalogue.sha256,
      "Frozen record · " + checksum,
      ...(answers ? ["Outcomes · " + answers.digest] : []),
    ].map((t) => node("p", t)),
  );
  el("panel").showModal();
};
el("close").onclick = () => el("panel").close();
reset();
