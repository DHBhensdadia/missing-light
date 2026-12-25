"use strict";
const $ = (id) => document.getElementById(id);
const data = JSON.parse($("data").textContent);
const names = {
  natural: "Natural",
  rules: "Physical rules",
  weighted: "Class weighted",
  balanced: "Balanced draws",
  unavailable: "Unavailable",
};
const questions = {
  cause: "Cause",
  location: "Location",
  reliability: "Reliability",
};
const el = (tag, value) => {
  const n = document.createElement(tag);
  if (value != null) n.textContent = value;
  return n;
};
const pct = (x) => (x == null ? "—" : (100 * x).toFixed(1) + "%");
const fmt = (x) => (x == null ? "—" : x.toFixed(4));
function list(values) {
  const table = el("dl");
  for (const [key, v] of values) {
    const row = el("div");
    row.append(el("dt", key), el("dd", v ?? "—"));
    table.append(row);
  }
  return table;
}
function panel(name, ...children) {
  $("heading").textContent = name;
  $("details").replaceChildren(...children);
  $("panel").showModal();
  $("panel").scrollTop = 0;
}
$("close").onclick = () => $("panel").close();
let task,
  model,
  arm,
  study,
  category,
  segment,
  stats,
  active,
  band = null;
const options = (name, items) =>
  $(name).replaceChildren(
    ...items.map(([title, value]) => new Option(title, value)),
  );
const population = () =>
  study.predictions.filter((r) => segment === "" || r.segment === segment);
const selected = () => study.predictions[active];
function label(j) {
  return j * 10 + "–" + (j + 1) * 10 + "%";
}
function binOf(row) {
  return row.p ? Math.min(9, Math.floor(row.p[category] * 10)) : -1;
}
function updateSignals(keep) {
  let rows = population();
  if (band != null) rows = rows.filter((r) => binOf(r) === band);
  const ordered = rows.sort(
    (a, b) => (b.p?.[category] ?? -1) - (a.p?.[category] ?? -1),
  );
  options(
    "signal",
    ordered.map((r) => [
      data.records[r.index].id +
        " · " +
        (r.p ? pct(r.p[category]) : r.decision),
      r.index,
    ]),
  );
  const id = rows.some((r) => r.index === keep) ? keep : rows[0]?.index;
  $("scope").textContent =
    (band == null ? "All scores" : label(band)) +
    " · " +
    rows.length +
    " signal" +
    (rows.length === 1 ? "" : "s");
  $("all").disabled = band == null && segment === "";
  if (id != null) {
    $("signal").value = String(id);
    show(id);
  }
}
function show(id) {
  active = id;
  const r = selected(),
    s = data.records[id];
  $("name").textContent = s.target;
  $("family").textContent = s.id + " · " + s.segment;
  $("decision").textContent = questions[task] + " · " + r.decision;
  $("truth").textContent = "Reference · " + (r.truth ?? "No label");
  $("ranking").replaceChildren();
  if (r.p) {
    const order = r.p
      .map((p, i) => [p, model.classes[i]])
      .sort((a, b) => b[0] - a[0]);
    for (const [p, k] of order) {
      const bar = el("div"),
        row = el("div"),
        track = el("i"),
        fill = el("b");
      bar.className = "score";
      row.className = "row";
      row.append(el("span", k), el("span", pct(p)));
      fill.style.width = p * 100 + "%";
      track.append(fill);
      bar.append(row, track);
      $("ranking").append(bar);
    }
  } else
    $("ranking").append(
      el(
        "p",
        !s.features
          ? "The upstream search missed this signal."
          : model.reason || "This task needs a measured positional offset.",
      ),
    );
  $("related").replaceChildren();
  for (const [key, spec] of Object.entries(data.tasks)) {
    if (key === task) continue;
    const method =
      spec.methods[arm] || spec.methods.natural || spec.methods.unavailable;
    const b = el("button");
    b.append(
      el("span", questions[key]),
      el("span", method.predictions[id].decision + " ›"),
    );
    b.onclick = () => {
      $("task").value = key;
      switchTask(id);
      $("signal").focus({ preventScroll: true });
    };
    $("related").append(b);
  }
  $("case").classList.remove("swap");
  void $("case").offsetWidth;
  $("case").classList.add("swap");
}
function choose(j, keep) {
  band = j;
  const bins = stats.bins[category];
  [...$("bands").children].forEach((button, i) =>
    button.setAttribute("aria-pressed", j === i),
  );
  const v = bins[j];
  $("bin").textContent = v
    ? label(j) +
      " band · predicted " +
      pct(v.predicted) +
      " · observed " +
      pct(v.observed) +
      " · " +
      v.count +
      " labels across " +
      v.groups +
      " groups."
    : stats.n
      ? "Choose a band to inspect its signals, including those without labels."
      : study.scored
        ? "Unlabelled predictions stay available for inspection."
        : "No scores for this question. Inspect a signal to see why.";
  updateSignals(keep);
}
function render(keep) {
  arm = $("arm").value;
  study = model.methods[arm];
  category = $("category").selectedIndex;
  segment = $("segment").value;
  stats = segment ? study.segments[segment] : study.calibration;
  $("origin").textContent = data.source;
  $("subtitle").textContent =
    study.total +
    " signals · " +
    study.scored +
    " scored · " +
    study.abstained +
    " abstained · " +
    study.missed +
    " missed upstream · " +
    study.unavailable +
    " unavailable";
  $("notice").hidden = stats.n > 0;
  $("notice").textContent =
    model.reason ||
    "No scored reference labels in this population. Frequencies are unavailable.";
  $("brier").textContent = stats.n
    ? fmt(stats.brier.p) + " · n = " + stats.n
    : "Unavailable";
  $("bands").replaceChildren();
  $("bands").hidden = $("scale").hidden = !study.scored;
  const members = population();
  stats.bins[category].forEach((v, j) => {
    const button = el("button");
    button.className = "band";
    const track = el("span");
    track.className = "track";
    const count = members.filter((r) => binOf(r) === j).length;
    const ratio = v.count
      ? v.hits + " / " + v.count
      : count
        ? count + " unlabelled"
        : "—";
    button.title =
      label(j) + " · " + count + " scored · " + v.count + " labelled";
    button.disabled = !count;
    if (v.count) {
      const start = el("i"),
        end = el("b"),
        line = el("em");
      start.style.left = v.predicted * 100 + "%";
      end.style.left = v.observed * 100 + "%";
      line.style.left = Math.min(v.predicted, v.observed) * 100 + "%";
      line.style.width = Math.abs(v.predicted - v.observed) * 100 + "%";
      track.append(line, start, end);
      button.setAttribute(
        "aria-label",
        label(j) +
          " " +
          ratio +
          " · mean " +
          pct(v.predicted) +
          " · observed " +
          pct(v.observed),
      );
    }
    button.append(el("span", label(j)), track, el("span", ratio));
    button.onclick = () => choose(j, null);
    $("bands").append(button);
  });
  choose(null, keep);
}
function switchTask(keep) {
  task = $("task").value;
  model = data.tasks[task];
  const arms = Object.keys(model.methods);
  options(
    "arm",
    arms.map((k) => [names[k], k]),
  );
  $("arm").value = arms.includes(arm)
    ? arm
    : arms.includes("natural")
      ? "natural"
      : arms[0];
  options(
    "category",
    model.classes.map((v) => [v, v]),
  );
  render(keep);
}
$("signal").onchange = () => show(Number($("signal").value));
$("task").onchange = () => switchTask(active);
$("arm").onchange =
  $("category").onchange =
  $("segment").onchange =
    () => render(active);
$("all").onclick = () => {
  $("segment").value = "";
  render(active);
  $("signal").focus({ preventScroll: true });
};
$("theme").onchange = () =>
  (document.documentElement.dataset.theme = $("theme").value);
$("reset").onclick = () => {
  $("segment").value = "";
  $("task").value = "cause";
  arm = "natural";
  switchTask(null);
  $("task").focus();
};
$("measurements").onclick = () => {
  const r = selected(),
    s = data.records[active];
  const items = [
    el("p", s.target + " · " + s.id),
    el("p", "Group " + s.group + " · " + s.segment),
  ];
  if (r.p) {
    items.push(
      el("h3", "Raw → calibrated → reported"),
      list(
        model.classes.map((k, i) => [
          k,
          [r.raw[i], r.calibrated[i], r.p[i]].map(pct).join(" → "),
        ]),
      ),
    );
  }
  if (s.features)
    items.push(
      el("h3", "Measured input"),
      list(
        Object.entries(s.features).map(([k, v]) => [
          k,
          Number(v.toPrecision(7)),
        ]),
      ),
    );
  else items.push(el("p", "Missed before classification."));
  panel("Signal record", ...items);
};
$("guide").onclick = () => {
  const labelNode = el("label", " Reduce transitions"),
    box = el("input");
  box.type = "checkbox";
  box.checked = document.documentElement.dataset.still === "true";
  box.onchange = () => (document.documentElement.dataset.still = box.checked);
  labelNode.prepend(box);
  const rows = model.classes.map((k, i) => [
    k,
    model.training.rows[i] + " / " + model.calibration.rows[i],
  ]);
  panel(
    "Method and source",
    el("p", data.training + " · " + data.source),
    el(
      "p",
      "Each task uses only its own reference labels. Location needs positional evidence. A neighbour can host a planet. Reliability concerns signal versus artifact.",
    ),
    el(
      "p",
      "The selected population filters the bands, signals and Brier score. Decisions and review budgets cover the whole sample. Bins include their lower edge. Only the last includes 100%.",
    ),
    el("h3", "Training / calibration labels"),
    list(rows),
    list([
      ["Method", names[arm]],
      ["Temperature", fmt(model.temperatures[arm])],
      ["Score floor", pct(data.threshold)],
      ["Class mix", model.prior_source],
      ["Model digest", data.model],
      ["Sample digest", data.sample],
    ]),
    el(
      "p",
      "Each calibration diagram uses reported scores. A short connector shows agreement within this sample. Sparse groups may be misleading. An empty count means no scored reference labels.",
    ),
    labelNode,
  );
};
$("matrix").onclick = () => {
  const box = el("div"),
    table = el("table");
  box.className = "matrix";
  box.tabIndex = 0;
  box.setAttribute("role", "region");
  box.setAttribute("aria-label", "Scrollable decision table");
  table.createCaption().textContent =
    "Reference rows · prediction columns · full sample";
  const tr = table.createTHead().insertRow();
  for (const k of ["Reference", ...study.columns]) {
    const th = el("th", k);
    th.scope = "col";
    tr.append(th);
  }
  const body = table.createTBody();
  study.confusion.forEach((values, j) => {
    const row = body.insertRow(),
      th = el("th", model.classes[j]);
    th.scope = "row";
    row.append(th);
    values.forEach((v, i) => {
      const td = row.insertCell();
      td.textContent = v;
      if (i === j) td.className = "diag";
    });
  });
  box.append(table);
  const c = study.by_class[category],
    b = study.calibration.brier;
  panel(
    "Decision errors",
    box,
    list([
      ["Without reference", study.unknown],
      ["Wrong labels", study.mistakes],
      ["Abstention / scored", pct(study.abstention)],
      [c.label + " precision", pct(c.precision)],
      ["Recall among scored", pct(c.recall)],
      ["Recall including misses", pct(c.end_to_end)],
    ]),
    el("h3", "Brier score · lower is better"),
    list([
      ["Raw", fmt(b.raw)],
      ["Calibrated", fmt(b.calibrated)],
      ["Reported", fmt(b.p)],
    ]),
    el(
      "p",
      "Wrong labels exclude missed, unavailable, abstained and unlabelled rows. Recall counts abstention as a loss. The full recall also includes missed and unavailable signals.",
    ),
  );
};
function precisionPlot(points) {
  const box = el("div"),
    ns = "http://www.w3.org/2000/svg",
    svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 410 176");
  svg.setAttribute("role", "img");
  svg.setAttribute(
    "aria-label",
    "Precision by recall. Use the threshold slider to read every point.",
  );
  const line = (d, color) => {
    const path = document.createElementNS(ns, "path");
    path.setAttribute("d", d);
    path.setAttribute("stroke", color);
    path.setAttribute("stroke-width", 1.8);
    path.setAttribute("fill", "none");
    svg.append(path);
  };
  line("M36 9V148H398", "var(--border)");
  for (const [x, y, label] of [
    [3, 15, "1.0"],
    [13, 151, "0"],
    [191, 169, "Recall"],
    [377, 169, "1.0"],
  ]) {
    const t = document.createElementNS(ns, "text");
    t.setAttribute("x", x);
    t.setAttribute("y", y);
    t.setAttribute("fill", "var(--dim)");
    t.textContent = label;
    svg.append(t);
  }
  let d = "M36 " + (148 - 139 * points[0][1]);
  for (const [, precision, recall] of points)
    d += " V" + (148 - 139 * precision) + " H" + (36 + 362 * recall);
  line(d, "var(--data)");
  const dot = document.createElementNS(ns, "circle");
  dot.setAttribute("r", 4);
  dot.setAttribute("fill", "var(--accent)");
  svg.append(dot);
  const input = el("input"),
    readout = el("p");
  input.type = "range";
  input.min = 0;
  input.max = points.length - 1;
  input.value = points.length - 1;
  input.setAttribute("aria-label", "Explore score thresholds");
  input.oninput = () => {
    const [v, p, r] = points[input.value];
    dot.setAttribute("cx", 36 + 362 * r);
    dot.setAttribute("cy", 148 - 139 * p);
    readout.textContent =
      "Floor " + fmt(v) + " · precision " + pct(p) + " · recall " + pct(r);
    input.setAttribute("aria-valuetext", readout.textContent);
  };
  input.oninput();
  box.append(svg, input, readout);
  return box;
}
$("review").onclick = () => {
  const c = study.by_class[category],
    q = c.review,
    j = category,
    pro = c.projection;
  const content = [
    el("p", c.label + " · full sample · " + names[arm]),
    list([
      ["Review places", data.capacity],
      ["Selected at " + pct(data.threshold), q.selected.length],
      ["Held in a tie", q.held.length],
      ["Hits / known", q.hits + " / " + q.known],
      ["Known precision", pct(q.precision)],
      ["Including unknowns", q.bounds.map(pct).join(" – ")],
    ]),
    el(
      "p",
      "One class at a time. A tied block crossing capacity stays out. Bounds treat every unknown as a miss or every unknown as a hit.",
    ),
  ];
  if (q.selected.length) {
    const input = el("select");
    input.setAttribute("aria-label", "Selected signal");
    for (const index of q.selected)
      input.add(
        new Option(
          data.records[index].id + " · " + pct(study.predictions[index].p[j]),
          index,
        ),
      );
    const b = el("button", "Inspect selected signal");
    b.onclick = () => {
      $("panel").close();
      $("segment").value = "";
      render(Number(input.value));
      $("signal").focus();
    };
    content.push(input, b);
  }
  content.push(
    el("h3", "Threshold comparison"),
    list(
      c.policies.map((p) => [
        "Floor " + pct(p.floor),
        p.load + " queued · " + pct(p.precision) + " precision",
      ]),
    ),
  );
  content.push(
    el("h3", "Precision versus recall"),
    list([
      ["Average precision", pct(c.curve.average_precision)],
      ["Labelled share", pct(study.calibration.prevalence[j])],
      ["Deployment share", pct(model.deployment?.[j])],
    ]),
  );
  if (c.curve.average_precision != null)
    content.push(precisionPlot(c.curve.points));
  if (pro)
    content.push(
      el("h3", "What if class proportions change?"),
      list([
        ["Same selection · equal mix", pct(pro.equal_mix_precision)],
        ["Same selection · deployment", pct(pro.fixed_selection_precision)],
        ["At matched review share", pct(pro.precision)],
        ["Projected load / cap", fmt(pro.load) + " / " + fmt(pro.capacity)],
      ]),
      el(
        "p",
        "Projection uses labelled cases weighted by class. It assumes the within-class score distributions stay fixed and the labels represent the population.",
      ),
    );
  else
    content.push(
      el(
        "p",
        "Need labelled scores for every class to project a different mix.",
      ),
    );
  panel("Review budget", ...content);
};
options("segment", [
  ["All groups", ""],
  ...[...new Set(data.records.map((s) => s.segment))].sort().map((s) => [s, s]),
]);
switchTask(null);
