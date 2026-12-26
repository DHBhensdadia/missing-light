"use strict";
const $ = (id) => document.getElementById(id),
  val = (id) => $(id).value;
const d = JSON.parse(valText("data")),
  r = d.release,
  audit = d.screening,
  cmp = d.comparison;
function valText(id) {
  return $(id).textContent;
}
const set = (id, s) => ($(id).textContent = s);
const fmt = (x, n = 2) => (x == null ? "—" : x.toFixed(n)),
  pct = (x) => (x == null ? "—" : fmt(x * 100, 1) + "%");
function node(tag, content = "") {
  const n = document.createElement(tag);
  n.textContent = content;
  return n;
}
function facts(id, items) {
  $(id).replaceChildren(
    ...items.map(([k, v]) => {
      const line = node("div");
      line.append(node("dt", k), node("dd", v));
      return line;
    }),
  );
}
function table(id, title, labels, rows) {
  const t = node("table");
  t.createCaption().textContent = title;
  const head = t.createTHead().insertRow();
  labels.forEach((x) => head.append(node("th", x)));
  const body = t.createTBody();
  rows.forEach((row) => {
    const tr = body.insertRow();
    row.forEach((x, i) => {
      const cell = node(i ? "td" : "th", x);
      cell.dataset.label = labels[i];
      tr.append(cell);
    });
  });
  $(id).replaceChildren(t);
}
function mark(p, k, attrs, txt = "") {
  const e = document.createElementNS("http://www.w3.org/2000/svg", k);
  Object.entries(attrs).forEach(([name, v]) => e.setAttribute(name, v));
  e.textContent = txt;
  p.append(e);
  return e;
}
function chart(id, label) {
  $(id).replaceChildren();
  return mark($(id), "svg", {
    viewBox: "0 0 500 222",
    role: "img",
    "aria-label": label,
  });
}
function line(svg, path, cls) {
  mark(svg, "path", { d: path, class: cls });
}
function label(svg, x, y, s, anchor = "middle") {
  mark(svg, "text", { x, y, "text-anchor": anchor }, s);
}
function click(id, fn) {
  $(id).onclick = fn;
}
function button(parent, name, fn) {
  const b = node("button", name);
  b.onclick = fn;
  $(parent).append(b);
}
const byId = (items) => new Map(items.map((c) => [c.id, c]));
const latest = byId(r.records),
  prior = byId(cmp?.baseline.records || []),
  changes = byId(cmp?.changes || []);
const ids = r.records.map((c) => c.id);
let lists = {},
  kept,
  current,
  older;
function view(id) {
  for (const [k, v] of Object.entries({
    work: "capacity",
    events: "signals",
    evolution: "releases",
  })) {
    $(k).setAttribute("aria-pressed", k === id);
    $(v).hidden = k !== id;
  }
}
function jump(key, id) {
  $("filter").value = key;
  select(id);
  view("events");
  $("system").focus();
}
function capacity(event) {
  const policy = d[val("mode")];
  const n = Number(val("budget"));
  const q = policy.points.findLast((p) => p.reviews <= n);
  kept = new Set(policy.order.slice(0, q.reviews));
  const svg = chart(
    "ruler",
    "Cumulative known positives retained and missed as review capacity increases. Horizontal axis in reviews.",
  );
  const max = Math.max(1, Number($("budget").max)),
    top = Math.max(policy.positives, 1);
  const x = (k) => 39 + (440 * k) / max,
    y = (k) => 183 - (162 * k) / top;
  for (const z of [0, 0.5, 1]) {
    const yy = y(Math.round(z * top));
    line(svg, "M39 " + yy + " H479", "grid");
    if (z !== 0.5 || top > 1)
      label(svg, 32, yy + 4, Math.round(z * top), "end");
  }
  for (const z of new Set([0, Math.floor(max / 2), max]))
    label(svg, x(z), 209, z);
  for (const [k, cls] of [
    ["retained", "data"],
    ["missed", "secondary"],
  ]) {
    let path = "M39 " + y(policy.points[0][k]);
    for (const point of policy.points)
      path += "H" + x(point.reviews) + "V" + y(point[k]);
    line(svg, path + "H479", cls);
    mark(svg, "circle", {
      cx: x(n),
      cy: y(q[k]),
      r: 4.5,
      fill: cls === "data" ? "var(--data)" : "var(--accent)",
    });
  }
  line(svg, "M" + x(n) + " 10V189", "cursor");
  set("limit", n);
  $("budget").setAttribute("aria-valuetext", n + " reviews maximum");
  set(
    "basis",
    policy.positives +
      " known positives · " +
      policy.known +
      " labels / " +
      ids.length +
      " systems. Complete ties enter together. The horizontal axis counts reviews.",
  );
  set("count", q.reviews + " reviews · " + q.saved + " saved");
  facts("selection", [
    ["Minimum fit score", q.cut == null ? "None selected" : fmt(q.cut, 4)],
    ["Reviews per 1,000", fmt(q.per_thousand, 1)],
    [
      "Known positives retained",
      q.retained + " / " + policy.positives + " · " + pct(q.recall),
    ],
    [
      "Known positives missed",
      q.missed + " · " + fmt(q.missed_per_thousand, 1) + " per 1,000",
    ],
    ["Unlabelled in / out", q.unknown + " / " + q.unknown_outside],
  ]);
  lists = {
    all: ["All systems", ids],
    kept: ["Selected", Array.from(kept)],
    lost: [
      "Missed positives",
      ids.filter((i) => !kept.has(i) && latest.get(i).truth === "positive"),
    ],
    audit: ["Random audit", audit.sample_ids],
    high: ["High rejects", audit.high_ids],
    rank: ["Novelty order", d.novelty.ranked],
    sync: ["Synchronized", d.novelty.clusters.flatMap((g) => g.ids)],
    missing: [
      "Unsupported",
      ids.filter((i) => latest.get(i).route === "unsupported"),
    ],
  };
  if (cmp)
    Object.assign(lists, {
      reopen: ["Reopen", cmp.reopen],
      affected: ["All affected", cmp.affected],
      gained: [
        "Gained signals",
        cmp.changes.filter((x) => x.status === "gained").map((x) => x.id),
      ],
      lostSignal: [
        "Lost signals",
        cmp.changes.filter((x) => x.status === "lost").map((x) => x.id),
      ],
      shifted: [
        "Shifted signals",
        cmp.changes.filter((x) => x.status === "shifted").map((x) => x.id),
      ],
      added: ["New systems", cmp.added],
      removed: ["Absent systems", cmp.removed],
    });
  const remembered = val("filter"),
    key = val("system");
  $("filter").replaceChildren(
    ...Object.entries(lists).map(([k, [name, items]]) => {
      const opt = new Option(name + " (" + items.length + ")", k);
      opt.disabled = !items.length;
      return opt;
    }),
  );
  $("filter").value = lists[remembered]?.[1].length ? remembered : "all";
  if (event?.type !== "input") select(key);
  for (const [id, group] of Object.entries({
    showIn: "kept",
    showOut: "lost",
    showAudit: "audit",
    showHigh: "high",
  })) {
    $(id).disabled = !lists[group][1].length;
    click(id, () => jump(group));
  }
}
function screening() {
  const m = ids.length - audit.supported;
  for (const [route, v] of Object.entries({
    pass: audit.passed,
    audit: audit.sampled,
    skipped: audit.skipped_fits,
    unsupported: m,
  })) {
    const segment = node("div");
    segment.style.flex = String(v);
    segment.className = route;
    $("routes").append(segment);
  }
  facts("costs", [
    ["Fast gate", fmt(audit.gate)],
    ["Through gate / sampled", audit.passed + " / " + audit.sampled],
    [
      "Deep fits avoided",
      audit.skipped_fits + " · " + pct(audit.saved_fraction),
    ],
    ["Unsupported", m + " · " + audit.unsupported_positive + " known positive"],
    [
      "Selective / uniform",
      fmt(audit.selective_seconds, 3) +
        " s / " +
        (d.uniform ? fmt(audit.uniform_seconds, 3) + " s" : "not run"),
    ],
  ]);
  set(
    "timing",
    "Screen and selected fits include the random audit. The optional uniform benchmark costs extra. Timings exclude release analysis and novelty.",
  );
  set("estimate", audit.hits + " high in " + audit.sampled + " sampled");
  set(
    "uncertainty",
    "Estimated total at or above " +
      fmt(r.threshold) +
      " among " +
      audit.rejected +
      " rejects · " +
      fmt(audit.estimate, 1) +
      " · exact 95% range " +
      audit.interval.join("–") +
      ".",
  );
  set(
    "measured",
    d.uniform
      ? "Uniform fits measured " +
          audit.actual_high +
          " high rejects, including " +
          audit.positive_high_rejects +
          " known positives."
      : "Only sampled rejects have fit scores. The unsampled results are unknown.",
  );
  set(
    "unknown",
    audit.positive_rejects +
      " known positives and " +
      audit.unknown_rejects +
      " unlabelled systems failed the fast gate. A high score alone cannot establish truth.",
  );
}
function select(id) {
  const items = lists[val("filter")][1];
  $("system").replaceChildren(...items.map((v) => new Option(v, v)));
  if (items.includes(id)) $("system").value = id;
  inspect();
}
function trace() {
  const a = current?.flux.loss_ppm,
    b = older?.flux.loss_ppm,
    i = Number(val("position"));
  const values = [...(a || []), ...(b || [])].filter((x) => x != null);
  const lo = Math.min(0, ...values),
    hi = Math.max(0, ...values);
  const svg = chart(
    "trace",
    "Median flux loss in parts per million. Each profile is aligned in its own event duration. Gaps are unmeasured bins.",
  );
  const x = (n) => 18 + n * 15.35,
    y = (v) => 20 + (155 * (v - lo)) / (hi - lo || 1);
  line(svg, "M18 " + y(0) + " H479 M" + x(15) + " 10V180", "grid");
  for (const n of [0, 10, 15, 20, 30])
    label(svg, x(n), 205, fmt((n - 15) / 10, 1));
  for (const [data, cls] of [
    [b, "secondary"],
    [a, "data"],
  ]) {
    if (!data) continue;
    let path = "",
      gap = true;
    data.forEach((v, k) => {
      if (v == null) {
        gap = true;
        return;
      }
      path += (gap ? "M" : "L") + x(k) + " " + y(v);
      gap = false;
      mark(svg, "circle", {
        cx: x(k),
        cy: y(v),
        r: k === i ? 5 : 2,
        fill: cls === "data" ? "var(--data)" : "var(--accent)",
      });
    });
    line(svg, path, cls);
  }
  line(svg, "M" + x(i) + " 8 V183", "cursor");
  const reading =
    fmt((i - 15) / 10, 1) +
    " durations · " +
    fmt(b?.[i], 1) +
    " → " +
    fmt(a?.[i], 1) +
    " ppm";
  set("sample", reading);
  $("position").setAttribute("aria-valuetext", reading);
}
function inspect() {
  const key = val("system"),
    i = $("system").selectedIndex;
  current = latest.get(key);
  older = prior.get(key);
  $("prev").disabled = i === 0;
  $("next").disabled = i >= $("system").length - 1;
  const c = current || older,
    z = c.novelty,
    f = c.flux,
    change = changes.get(key);
  set("target", c.target);
  set(
    "status",
    key +
      " · " +
      (current
        ? c.route + " · " + (kept.has(key) ? "selected" : "outside budget")
        : "absent in this release") +
      " · " +
      (c.truth || "outcome unknown") +
      " · " +
      c.review,
  );
  set(
    "series",
    (older
      ? "Earlier dashed · " +
        older.product +
        " · " +
        fmt(older.flux.hours) +
        " h. "
      : "") +
      (current
        ? "Current solid · " + current.product + " · " + fmt(f.hours) + " h. "
        : "") +
      "Each uses its own duration. A dash marks absent data.",
  );
  trace();
  const sync = z?.status === "synchronous",
    rank = (current ? d.novelty.ranked : []).indexOf(key);
  set(
    "warning",
    !z
      ? "Too few bins or comparable profiles for novelty."
      : sync
        ? "Synchronized shape · possible instrumental pattern. Excluded from novelty ranking."
        : (rank >= 0 ? "Novelty rank " + (rank + 1) + " · " : "") +
          "Fifth-neighbour distance " +
          fmt(z.distance) +
          (z.clock
            ? ". No synchronized group found."
            : ". Detector clock missing. Coincidence unchecked."),
  );
  facts("diagnostics", [
    ["Sector / detector", c.sector + " / " + c.detector],
    ["Cadence index", c.tick ?? "Unavailable"],
    ["Fast / fit score", fmt(c.fast) + " / " + fmt(c.fit?.score)],
    ["Best chord", c.fit?.kind || "No fit"],
    [
      "Depth (ppm)",
      c.fit ? fmt(c.fit.depth_ppm, 1) + " ± " + fmt(c.fit.error_ppm, 1) : "—",
    ],
    ["Supplied period (d)", fmt(f.period_days, 5)],
  ]);
  $("relatives").replaceChildren();
  if (current && z) {
    if (z.similar_group) {
      $("warning").append(
        " Similar shape in synchronized group " + z.similar_group + ".",
      );
      button("relatives", "Inspect group " + z.similar_group, () =>
        jump("sync", z.similar_group),
      );
    }
    const linked = sync
      ? d.novelty.clusters.find((g) => g.anchor === z.anchor).ids
      : z.neighbors;
    $("relatives").append(
      node("span", sync ? "Same cadence" : "Similar shapes"),
    );
    for (const link of linked.filter((s) => s !== key).slice(0, 6))
      button("relatives", link, () => jump("all", link));
  }
  set(
    "reopen",
    change
      ? (change.reopen
          ? "Reopen · "
          : change.affected
            ? "Unreviewed · "
            : "Keep · ") + change.status
      : !cmp
        ? "Single release"
        : current
          ? "Added system"
          : "Removed system",
  );
  const evidence = [];
  for (const [name, entry] of [
    ["Earlier", older],
    ["Current", current],
  ])
    if (entry) {
      evidence.push(
        [
          name + " · observations",
          entry.flux.observed + " · " + entry.flux.roots.join(", "),
        ],
        [
          name + " · host",
          entry.catalogue.host +
            " · " +
            fmt(entry.catalogue.radius_solar, 3) +
            " R☉ · light " +
            pct(entry.catalogue.fraction),
        ],
      );
    }
  facts("inputs", evidence);
  set("effects", "");
  set("joint", "");
  if (change) {
    const value = (q) => [
      q.signal === null ? "—" : q.signal ? "High" : "Low",
      fmt(q.score),
      fmt(q.period_days, 4),
      fmt(q.radius_solar, 4),
      q.review,
      q.truth || "—",
    ];
    table(
      "effects",
      "One input changed from the earlier release in each intermediate row",
      ["Evidence", "Call", "Score", "Days", "Radius (R☉)", "Review", "Truth"],
      [
        ["Earlier", ...value(change.before)],
        ...Object.entries(change.steps).map(([k, v]) => [k, ...value(v.claim)]),
        ["Current", ...value(change.after)],
      ],
    );
    set(
      "joint",
      "Changed fields · " +
        (change.changed.map((x) => x.replaceAll("_", " ")).join(", ") ||
          "none") +
        (change.joint_only.length
          ? " · joint effect only on " +
            change.joint_only.map((x) => x.replaceAll("_", " ")).join(", ")
          : ""),
    );
  }
}

function comparison() {
  const drift = cmp.drift,
    s = drift.controls;
  set(
    "versions",
    cmp.baseline.name +
      " · " +
      cmp.baseline.date +
      " → " +
      r.name +
      " · " +
      r.date,
  );
  function group(id, stats, title) {
    const vals = [stats.before, stats.after];
    const row = (k, fn) => [k, ...vals.map(fn)];
    table(
      id,
      title,
      ["Measure", "Earlier", "Current"],
      [
        row("Systems", (a) => a.n),
        row("Positive / known", (a) => a.positives + " / " + a.known),
        row("Fit failures", (a) => a.failed + " · " + pct(a.failure_rate)),
        row("Median score", (a) => fmt(a.quartiles?.[1])),
        row("Errors / evaluated", (a) => a.errors + " / " + a.evaluated),
        row("Error rate", (a) => pct(a.error_rate)),
        row("Missing clocks", (a) => a.missing_clock),
        row("No probability", (a) => a.missing_probability),
        row("Calibration pairs", (a) => a.calibration.n),
        row(
          "Brier / ECE",
          (a) =>
            fmt(a.calibration.brier, 3) + " / " + fmt(a.calibration.ece, 3),
        ),
      ],
    );
  }
  group("batches", drift, "All available systems");
  set(
    "distribution",
    "Calibration uses supplied probabilities only. ECE uses five fixed bins. Missing evidence is shown as a dash.",
  );
  set(
    "drift",
    s.paired
      ? s.fixes + " fixed · " + s.harms + " harmed"
      : "No paired controls",
  );
  group(
    "controls",
    s,
    s.paired +
      " scored pairs · " +
      s.excluded.length +
      " ineligible matched controls",
  );
  set(
    "inference",
    (s.paired
      ? "Paired exact p " +
        (s.exact_p < 0.001 ? "< 0.001" : fmt(s.exact_p, 3)) +
        ". "
      : "") +
      "Fixed controls keep the same observations, stellar solution and binary outcome. Small or missing controls limit conclusions about performance.",
  );
  table(
    "mix",
    "Groups per attribute and total variation",
    ["Attribute", "Earlier", "Current", "Variation"],
    Object.entries(drift.population).map(([k, v]) => [
      k,
      Object.keys(v.before).length,
      Object.keys(v.after).length,
      fmt(v.total_variation, 3),
    ]),
  );
  set(
    "membership",
    cmp.changes.length +
      " matched · " +
      cmp.added.length +
      " added · " +
      cmp.removed.length +
      " absent",
  );
  set(
    "summaryChanges",
    cmp.reopen.length +
      " cases to reopen among " +
      cmp.affected.length +
      " affected · threshold " +
      fmt(cmp.baseline.threshold) +
      " → " +
      fmt(r.threshold) +
      " · " +
      cmp.baseline.method +
      " → " +
      r.method,
  );
  for (const k of [
    "reopen",
    "affected",
    "gained",
    "lostSignal",
    "shifted",
    "added",
    "removed",
  ])
    if (
      lists[k][1].length &&
      (k !== "affected" || cmp.affected.length !== cmp.reopen.length)
    )
      button("links", lists[k][0] + " · " + lists[k][1].length, () => jump(k));
}
function reset() {
  $("filter").value = "all";
  $("mode").value = "workload";
  $("budget").max = Math.max(d.workload.budget, d.workload.order.length, 1);
  $("budget").value = d.workload.budget;
  $("position").value = 15;
  document.querySelectorAll("details").forEach((n) => (n.open = false));
  capacity();
  select(ids[0]);
  view("work");
}
$("mode").options[1].disabled = !d.uniform;
$("evolution").hidden = !cmp;

set("edition", r.kind + " · " + r.name + " · " + r.date);
set("frame", r.population);
screening();
reset();
if (cmp) comparison();
$("mode").onchange = () => {
  $("budget").max = Math.max(d.workload.budget, d[val("mode")].order.length, 1);
  capacity();
};
$("budget").onchange = () => select(val("system"));
$("budget").oninput = capacity;
$("position").oninput = trace;
$("filter").onchange = () => select();
$("system").onchange = inspect;
click("next", () => {
  $("system").selectedIndex++;
  inspect();
});
click("prev", () => {
  $("system").selectedIndex--;
  inspect();
});
for (const k of ["work", "events", "evolution"]) click(k, () => view(k));
click("reset", reset);
$("theme").onchange = () => {
  const root = document.documentElement;
  root.classList.add("still");
  root.dataset.theme = val("theme");
  requestAnimationFrame(() =>
    requestAnimationFrame(() => root.classList.remove("still")),
  );
};
click("guide", () => {
  set("dialogTitle", "Reading the survey");
  $("notes").replaceChildren(
    ...[
      "At most one signal per target. The ruler keeps whole score groups. Outcomes only count observed errors. How the sample was selected matters.",
      "Fast screening compares central and flanking losses. The deeper search fits integrated disk profiles against an affine baseline. Scores are amplitude over effective noise. The review budget and the fixed high-score threshold answer different questions.",
      "Audit seed " +
        audit.seed +
        ". The interval inverts sampling without replacement. It estimates the number of high scores among all rejects, including those sampled. Only systems passing the gate enter the selective review list.",
      "Use Signals to inspect synchronized profiles before unexplained shapes. A repeated pattern across at least three systems on one detector cadence can have a common instrumental or sky origin. No physical class is inferred. " +
        d.novelty.unchecked +
        " profiles lack clock indices.",
      "The conditional companion radius assumes a dark object with an undiluted depth equal to squared radius ratio. Limb darkening, grazing and host uncertainty can bias it. Reopening is a recommendation. It changes no saved review.",
      "Current SHA-256 · " + r.sha256,
      ...(cmp
        ? ["Earlier SHA-256 · " + cmp.baseline.sha256]
        : [
            "No earlier release supplied. Use a uniform benchmark for release comparisons.",
          ]),
    ].map((t) => node("p", t)),
  );
  $("panel").showModal();
});
click("close", () => $("panel").close());
