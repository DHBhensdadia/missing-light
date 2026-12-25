"use strict";
const $ = (id) => document.getElementById(id),
  data = JSON.parse($("data").textContent);
const labels = {
  local: "Transit window",
  orbit: "Full orbit",
  paired: "Paired views",
  coarse: "Coarse bins",
  fusion: "All diagnostics",
  without_events: "Omit events",
  without_image: "Omit image",
  without_pointing: "Omit pointing",
  without_trend: "Omit trend",
  longer: "Longer TESS fit",
  transfer: "Kepler → TESS",
  masked: "Masked pretraining",
  rule: "Eclipse contrast",
};
const fmt = (x) => (x == null ? "—" : x.toFixed(3)),
  mean = (a) => (a.length ? a.reduce((s, v) => s + v, 0) / a.length : null);
const put = (id, text) => ($(id).textContent = text);
function add(parent, tag, text, cls) {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (text != null) el.textContent = text;
  parent.append(el);
  return el;
}
function plot(view, k) {
  const track = view[k],
    local = k === "local",
    box = $("tracks"),
    title = add(box, "div", null, "line");
  add(title, "strong", local ? "Transit window" : "Full orbit");
  const valid = track.values.filter((x) => x != null),
    ppm = valid.map((x) => (x - 1) * 1e6);
  const lo = Math.min(0, ...ppm),
    hi = Math.max(0, ...ppm);
  add(
    title,
    "span",
    valid.length
      ? Math.round(lo) + " to " + Math.round(hi) + " ppm"
      : "No samples",
  );
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  function draw(tag, attrs) {
    const el = document.createElementNS(svg.namespaceURI, tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
    svg.append(el);
    return el;
  }
  svg.setAttribute("role", "img");
  svg.setAttribute(
    "aria-label",
    title.textContent +
      ". " +
      valid.length +
      " observed bins of " +
      track.values.length +
      ". Centre marks the predicted event.",
  );
  box.append(svg);
  const y = (v) => 6 + (88 * (hi - v)) / Math.max(1, hi - lo) + "%";
  draw("line", {
    x1: 0,
    x2: "100%",
    y1: y(0),
    y2: y(0),
    stroke: "var(--line)",
  });
  draw("line", {
    x1: "50%",
    x2: "50%",
    y1: 0,
    y2: "100%",
    stroke: "var(--border)",
    "stroke-dasharray": "3 5",
  });
  track.values.forEach((v, i) => {
    if (v == null) return;
    const x = (i + 0.5) / track.values.length;
    const a = draw("circle", {
      cx: x * 100 + "%",
      cy: y((v - 1) * 1e6),
      r: local ? 2.6 : 2.1,
      fill: local ? "var(--accent)" : "var(--data)",
    });
    const tip = document.createElementNS(svg.namespaceURI, "title");
    tip.textContent =
      ((x - 0.5) * (local ? 5 : 1)).toFixed(3) +
      (local ? " durations" : " phase") +
      " · " +
      Math.round((v - 1) * 1e6) +
      " ppm · " +
      track.counts[i] +
      " points";
    a.append(tip);
  });
  const scale = add(box, "div", null, "line");
  add(scale, "span", local ? "−2.5 durations" : "−0.5 phase");
  add(scale, "span", valid.length + " / " + track.values.length + " bins");
  add(scale, "span", local ? "+2.5" : "+0.5");
}
let group, index;
function show(row, arm, test, scenario) {
  group = row.name;
  if (!row.ids.includes(index)) index = row.ids[0];
  const r = data.info[index],
    coarse = arm === "coarse";
  const view =
    data.views[
      coarse ? "coarse" : scenario === "no_image" ? "nominal" : scenario
    ][index];
  const base = test.scores.paired[index],
    value = test.scores[arm][index];
  put("target", r.target);
  put(
    "truth",
    r.label == null
      ? "Unlabelled"
      : r.label
        ? "Positive label"
        : "Negative label",
  );
  $("products").replaceChildren();
  for (const i of row.ids) {
    const tag = data.info[i].slice;
    const repeated = row.ids.some((j) => j !== i && data.info[j].slice === tag);
    const button = add(
      $("products"),
      "button",
      repeated ? tag + " · " + data.info[i].id : tag,
    );
    button.setAttribute("aria-pressed", i === index);
    button.onclick = () => {
      index = i;
      show(row, arm, test, scenario);
      $("products").children[row.ids.indexOf(i)].focus({ preventScroll: true });
    };
  }
  put(
    "score",
    value == null
      ? "Insufficient event or baseline coverage"
      : `Paired ${fmt(base)}  ·  ${labels[arm]} ${fmt(value)}`,
  );
  put(
    "exposure",
    `${(r.period * (scenario === "drift" ? 1.01 : 1)).toFixed(5)} d · ${r.hours.toFixed(2)} h duration · ${view.events} events · ${view.observed} samples`,
  );
  $("tracks").replaceChildren();
  plot(view, "local");
  plot(view, "orbit");
  const diag = { ...view.diagnostics };
  if (coarse) diag.image = data.views.nominal[index].diagnostics.image;
  if (scenario === "no_image") diag.image = null;
  const fit = data.fits[arm];
  $("families").replaceChildren();
  for (const [key, title] of Object.entries({
    trend: "Trend",
    pointing: "Pointing",
    events: "Events",
    image: "Image",
  })) {
    const used = fit?.scales[key] != null;
    add($("families"), "dt", title);
    const values = diag[key];
    add(
      $("families"),
      "dd",
      values == null
        ? "Unavailable"
        : values.map((x) => Number(x.toPrecision(3))).join(" · ") +
            (used ? " · used" : " · off"),
    );
  }
  put(
    "scaleNote",
    "Points show measured bin medians relative to unity. Each plot has its own range. " +
      (coarse
        ? "Showing coarse bins. Image diagnostics belong to the original fold."
        : "Empty bins stay blank."),
  );
}
function refresh() {
  const scenario = $("condition").value,
    product = $("product").value,
    test = data.conditions[scenario];
  const desired = $("method").value || "transfer";
  $("method").replaceChildren();
  for (const [k, name] of Object.entries(labels))
    if (k !== "paired" && test.scores[k]) $("method").add(new Option(name, k));
  $("method").value = test.scores[desired] ? desired : "local";
  const arm = $("method").value;
  const s = product ? test.products[product] : test.overall;
  const a = s.methods[arm],
    b = s.methods.paired;
  put("metric", fmt(b.ap) + " → " + fmt(a.ap));
  put(
    "support",
    `${s.supported} / ${s.total} systems · ${s.positive} positive of ${s.labelled} labelled`,
  );
  put("budget", "Review up to " + data.capacity + " systems");
  put(
    "review",
    `${a.selected.length} selected · ${a.hits} positive of ${a.known} known · ${a.held} held at tie`,
  );
  if (test.matched && !product) {
    const { original, changed } = test.matched;
    put("contrast", "Matched AP · original → changed");
    put(
      "interval",
      fmt(original.methods[arm].ap) +
        " → " +
        fmt(changed.methods[arm].ap) +
        " · " +
        changed.labelled +
        " labelled systems",
    );
  } else if (a.vs_paired?.interval) {
    put("contrast", "AP change · 95% bootstrap range");
    put(
      "interval",
      fmt(a.vs_paired.delta) +
        "  [" +
        a.vs_paired.interval.map(fmt).join(", ") +
        "] · " +
        a.vs_paired.replicates +
        " draws",
    );
  } else {
    put("contrast", "ROC area · paired → comparison");
    put("interval", fmt(b.auc) + " → " + fmt(a.auc));
  }
  put("filled", "● " + labels[arm]);
  const groups = new Map();
  data.info.forEach((r, i) => {
    if (r.mission === "TESS" && (!product || product === r.slice)) {
      if (!groups.has(r.group)) groups.set(r.group, []);
      groups.get(r.group).push(i);
    }
  });
  const rows = Array.from(groups, ([name, ids]) => {
    const avg = (k) =>
      mean(ids.map((i) => test.scores[k][i]).filter((x) => x != null));
    return { name, ids, score: avg(arm), base: avg("paired") };
  }).sort((a, b) => (b.score ?? -1) - (a.score ?? -1));
  const selected = rows.find((row) => row.name === group) || rows[0];
  const list = $("rows");
  list.replaceChildren();
  function choose(row) {
    for (const other of rows)
      other.button.setAttribute("aria-pressed", other === row);
    show(row, arm, test, scenario);
  }
  for (const row of rows) {
    const button = add(list, "button", null, "row");
    row.button = button;
    const title = data.info[row.ids[0]].target;
    add(button, "span", title);
    const band = add(button, "b");
    if (row.score != null) {
      const connector = add(band, "span");
      connector.style.left = Math.min(row.base, row.score) * 100 + "%";
      connector.style.width = Math.abs(row.base - row.score) * 100 + "%";
      add(band, "i").style.left = row.base * 100 + "%";
      add(band, "em").style.left = row.score * 100 + "%";
    }
    add(button, "span", fmt(row.score));
    const review = a.selected.includes(row.name);
    button.setAttribute(
      "aria-description",
      "Paired " +
        fmt(row.base) +
        " · comparison " +
        fmt(row.score) +
        (review ? " · selected for review" : ""),
    );
    if (review) button.classList.add("chosen");
    button.onclick = () => choose(row);
  }
  choose(selected);
  const offset =
    selected.button.getBoundingClientRect().top -
    list.getBoundingClientRect().top;
  list.scrollTop += offset - parseFloat(getComputedStyle(list).paddingTop);
}
function notes() {
  const box = $("notes"),
    heading = (t) => add(box, "h3", t),
    line = (t) => add(box, "p", t);
  heading("Can the encoder identify the instrument?");
  line(
    "ROC area on original held-out systems. Each linear probe reads frozen features before supervised adaptation. Chance is 0.5. A dash means insufficient support.",
  );
  for (const [task, title] of Object.entries({
    signal: "TESS label",
    mission: "TESS vs Kepler",
    cadence: "TESS ≤300 s vs slower",
  })) {
    const start = data.probes.random[task],
      end = data.probes.masked?.[task];
    line(
      title +
        " · initial " +
        fmt(start?.auc) +
        " · masked " +
        fmt(end?.auc) +
        (start
          ? ` · ${start.groups} systems (${start.positives} positive, ${start.negatives} negative)`
          : ""),
    );
  }
  line(
    "Each system contributes once per probe class. The same star may have both cadences. Instrument separation can reflect sampling, population or processing differences.",
  );
  heading("Fit evidence");
  for (const [k, v] of Object.entries(data.counts))
    line(
      `${k} · ${v.groups} systems · ${v.used} / ${v.supplied} observations used`,
    );
  for (const [k, v] of Object.entries(data.history.reconstruction || {}))
    line(
      `${k} · training reconstruction MSE ${fmt(v.before)} → ${fmt(v.after)} on ${v.masked} masked bins`,
    );
  for (const reason of Object.values(data.unavailable)) line(reason);
  line(
    "The paired model fits both windows on TESS for 32 updates. Compare single windows, coarser bins, diagnostic omissions, 64 TESS updates, Kepler initialization, masked reconstruction or eclipse contrast. Stress tests keep weights fixed. Altered folds drop incompatible images.",
  );
  heading("How to read the comparison");
  line(
    "Average precision (AP) weights precision by the recall gained at each distinct score. Higher scores rank first. A rule beside the system marks selection for review. Ties that exceed capacity are held together. Unknown labels count towards capacity only.",
  );
  line(
    "All products averages supported observations within each system. The original comparison resamples labelled systems together for both methods. Matched tests retain observations supported under both conditions. Small samples can give unstable estimates.",
  );
  line(
    "Trend and pointing show event minus baseline and baseline spread in input units. Events show median fractional depth, scatter and odd/even contrast. Image shows offset in pixels, peak fraction and RMS radius. Only measured families enabled by the fit are used.",
  );
  heading("Provenance");
  line(data.training);
  line(data.source);
  line("Model " + data.model);
  line("Sample " + data.test);
}
put("source", data.source);
for (const k of Object.keys(data.conditions.nominal.products))
  $("product").add(new Option(k, k));
for (const k of ["condition", "product", "method"]) $(k).onchange = refresh;
$("theme").onchange = () => {
  const root = document.documentElement;
  root.classList.add("still");
  root.dataset.theme = $("theme").value;
  requestAnimationFrame(() =>
    requestAnimationFrame(() => root.classList.remove("still")),
  );
};
$("reset").onclick = () => {
  group = index = undefined;
  for (const k of ["condition", "product"]) $(k).selectedIndex = 0;
  $("method").replaceChildren();
  refresh();
};
$("guide").onclick = () => $("panel").showModal();
$("close").onclick = () => $("panel").close();
notes();
refresh();
