"use strict";
const $ = (id) => document.getElementById(id);
const put = (id, value) => {
  $(id).textContent = value;
};
const on = (id, event, listener) => $(id).addEventListener(event, listener);
function element(parent, tag, text) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  parent.append(node);
  return node;
}
function detail(parent, label, value) {
  const pair = element(parent, "div");
  element(pair, "dt", label);
  return element(pair, "dd", value);
}
const report = JSON.parse($("data").textContent);
const { meta, rows, result, ticks, medians } = report;
const params = report.window.parameters;
const names = { pre: "Before", center: "Centre", post: "After" };
const measured = result.status === "measured";
const status = measured
  ? "Measured"
  : result.status === "insufficient_samples"
    ? "Insufficient samples"
    : "Nonpositive baseline";
const loss = measured
  ? (result.loss_ppm !== 0 &&
    (Math.abs(result.loss_ppm) < 0.01 || Math.abs(result.loss_ppm) > 1e8)
      ? result.loss_ppm.toExponential(3)
      : result.loss_ppm.toLocaleString("en-US", {
          maximumFractionDigits: 2,
          minimumFractionDigits: 2,
        })) + " ppm"
  : "Unavailable";
const contribution = (r) =>
  r.excluded.join(" · ") || names[r.band] || "Outside bands";
const usable = rows.filter((r) => !r.excluded.length).length;
const memberCount = Object.values(result.counts).reduce((a, b) => a + b, 0);
const lookup = new Map(rows.map((r, i) => [r.cadence, i]));
let index = report.initial,
  tableMode = false,
  theme = "night",
  still = false;
const pageSize = 7;
const sample = () => rows[index];
const description = (r) =>
  "Cadence " +
  r.cadence +
  ", row " +
  r.row +
  ", TDB offset " +
  r.time +
  " days, flux " +
  (r.flux === null ? "missing" : r.flux + " " + meta.flux_unit) +
  ", " +
  contribution(r);
function overview() {
  put("kind", (report.simulated ? "Simulated · " : "") + "Event window");
  put("title", meta.target.replace(/^TIC:(\d+)$/, "TIC $1"));
  document.title = meta.target + " · Missing Light";
  put(
    "source",
    [meta.observation, meta.product, meta.flux_column].join("   /   "),
  );
  put("measureLabel", "Central light loss");
  put("measure", loss);
  put(
    "scatter",
    measured
      ? result.resampling_sd_ppm == null
        ? "Resampling unavailable"
        : "Resampling SD " + result.resampling_sd_ppm.toPrecision(4) + " ppm"
      : status,
  );
  put("units", "Flux  ·  " + meta.flux_unit);
  put(
    "clock",
    "Centre " +
      params.center +
      " d  /  JD " +
      meta.reference_jd +
      " + offset (TDB)  /  Duration " +
      params.duration_hours +
      " h",
  );
  const rounded = (n) => Number(n.toPrecision(6));
  const pattern = measured
    ? "Centre median " +
      rounded(medians.center) +
      " versus " +
      rounded(medians.pre) +
      " before and " +
      rounded(medians.post) +
      " after (" +
      meta.flux_unit +
      ")."
    : status + ". No loss estimate.";
  put(
    "summary",
    pattern +
      " " +
      memberCount +
      " of " +
      rows.length +
      " timed samples contribute. " +
      (rows.length - usable) +
      " excluded, " +
      (usable - memberCount) +
      " outside the bands. " +
      report.untimed +
      " untimed in the source.",
  );
  $("legend").hidden = !usable;
  $("selection").hidden = !rows.length;
  $("empty").hidden = !!rows.length;
  $("cursor").max = Math.max(0, rows.length - 1);
  put("fluxHeading", "Flux (" + meta.flux_unit + ")");
}
function graphic(tag, attrs, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs))
    node.setAttribute(key, value);
  if (text != null) node.textContent = text;
  $("chart").append(node);
  return node;
}
let positions = [];
function draw() {
  const svg = $("chart"),
    w = svg.clientWidth,
    h = svg.clientHeight;
  if (!w || tableMode) return;
  svg.replaceChildren();
  const em = parseFloat(getComputedStyle(svg).fontSize);
  const text = (x, y, t, anchor = "middle") =>
    graphic("text", { x, y, "text-anchor": anchor }, t);
  const maxLabel = Math.max(0, ...ticks.map((t) => t.length));
  const compact = w < em * 33;
  const narrow = maxLabel * em * 0.63 > w * 0.26;
  const left =
    ticks.length && !narrow
      ? Math.max(3 * em, (maxLabel * 0.63 + 1) * em)
      : 1.3 * em;
  const right = w - 1.55 * em,
    span = right - left;
  const top = em * 3,
    bottom = h - em * 6,
    rail = h - em * 4.4;
  const X = (x) => left + span * x;
  const Y = (y) => bottom - (bottom - top) * y;
  for (const [a, b, key] of [
    [0, 0.25, "pre"],
    [0.425, 0.575, "center"],
    [0.75, 1, "post"],
  ]) {
    graphic("rect", {
      class: "band",
      x: X(a),
      y: 2 * em,
      width: (b - a) * span,
      height: rail - 1.45 * em,
    });
    text(
      X((a + b) / 2),
      1.2 * em,
      compact
        ? ["Pre", "Mid", "Post"][Object.keys(names).indexOf(key)]
        : names[key] + " · " + result.counts[key],
    );
    graphic("path", {
      d: "M" + X(a) + " " + 2 * em + "H" + X(b),
      stroke: "var(--border)",
    });
  }
  ticks.forEach((tick, i) => {
    const y = Y(ticks.length === 1 ? 0.5 : i / (ticks.length - 1));
    if (!narrow) text(left - em * 0.6, y + em * 0.35, tick, "end");
    graphic("line", { class: "grid", x1: left, x2: right, y1: y, y2: y });
  });
  put(
    "units",
    "Flux  ·  " +
      meta.flux_unit +
      (narrow ? " · Range " + ticks[0] + " to " + ticks.at(-1) : ""),
  );
  const duration = Number(params.duration_hours);
  const scaled = duration < 0.001 || duration >= 5000;
  for (let i = -2; i <= 2; i++) {
    if (compact && Math.abs(i) === 1) continue;
    const x = X((i + 2) / 4);
    const value = duration * i;
    const label =
      i === 0 ? "0" : scaled ? String(i) : String(Number(value.toPrecision(3)));
    text(
      x,
      h - em * 2.45,
      label.replace("-", "−"),
      i === -2 ? "start" : i === 2 ? "end" : "middle",
    );
  }
  text(
    X(0.5),
    h - em * 0.55,
    scaled ? "Durations from centre" : "Hours from centre",
  );
  graphic("line", {
    x1: left,
    x2: right,
    y1: rail,
    y2: rail,
    stroke: "var(--line)",
  });
  let points = "",
    crosses = "";
  positions = rows.map((r) => {
    const x = X(r.x),
      y = r.excluded.length ? rail : Y(r.y);
    const start = "M" + x.toFixed(2) + " " + y.toFixed(2);
    if (r.excluded.length) crosses += start + "m-3 -3l6 6m-6 0l6 -6";
    else points += start + "h0.01";
    return [x, y];
  });
  if (!points) {
    text(X(0.5), Y(0.5), rows.length ? "No eligible flux" : "No timed samples");
    if (rows.length)
      text(X(0.5), Y(0.5) + 1.65 * em, rows.length + " excluded");
  }
  if (points) graphic("path", { d: points, class: "marks", fill: "none" });
  if (crosses && points)
    graphic("path", { d: crosses, class: "cross", fill: "none" });
  if (rows.length) {
    graphic("line", { id: "guide", y1: points ? em * 2 : rail - em, y2: rail });
    graphic("circle", { id: "marker", r: 7.5 });
    mark();
  }
}
function mark() {
  const pair = positions[index];
  if (!pair) return;
  const [x, y] = pair;
  $("guide").setAttribute("x1", x);
  $("guide").setAttribute("x2", x);
  $("marker").setAttribute("cx", x);
  $("marker").setAttribute("cy", y);
}
on("chart", "click", (e) => {
  const box = $("chart").getBoundingClientRect();
  let nearest = null,
    best = 24 * 24;
  positions.forEach(([x, y], i) => {
    const d = (e.clientX - box.left - x) ** 2 + (e.clientY - box.top - y) ** 2;
    if (d < best) {
      nearest = i;
      best = d;
    }
  });
  if (nearest !== null) select(nearest);
});
function ledger() {
  const offset = Math.floor(index / pageSize) * pageSize;
  const body = $("entries"),
    focused = body.contains(document.activeElement);
  body.replaceChildren();
  put(
    "caption",
    "TDB days relative to JD " +
      meta.reference_jd +
      ". Select a cadence for details.",
  );
  rows.slice(offset, offset + pageSize).forEach((r, k) => {
    const tr = element(body, "tr");
    const th = element(tr, "th");
    th.scope = "row";
    const btn = element(th, "button", r.cadence);
    btn.setAttribute("aria-pressed", offset + k === index);
    if (offset + k === index) {
      tr.className = "chosen";
      const mark = element(btn, "span", " ✓");
      mark.setAttribute("aria-hidden", "true");
    }
    btn.onclick = () => select(offset + k);
    for (const value of [r.time, r.flux ?? "Missing", contribution(r), r.row])
      element(tr, "td", value);
  });
  if (focused)
    body.querySelector(".chosen button")?.focus({ preventScroll: true });
  put(
    "pages",
    rows.length
      ? offset +
          1 +
          "–" +
          Math.min(offset + pageSize, rows.length) +
          " of " +
          rows.length
      : "No timed samples",
  );
  $("earlier").disabled = !offset;
  $("later").disabled = offset + pageSize >= rows.length;
}
function mode(table) {
  tableMode = table;
  $("ledger").hidden = !table;
  $("figure").hidden = table;
  $("plot").setAttribute("aria-pressed", !table);
  $("table").setAttribute("aria-pressed", table);
  put("viewHeading", table ? "Timed samples" : "Light curve");
  if (table) ledger();
  else draw();
}
on("plot", "click", () => mode(false));
on("table", "click", () => mode(true));
on("earlier", "click", () =>
  select(Math.floor(index / pageSize) * pageSize - pageSize),
);
on("later", "click", () =>
  select(Math.floor(index / pageSize) * pageSize + pageSize),
);
let context,
  osc,
  audioRequest = 0;
function stop() {
  audioRequest++;
  if (osc) {
    osc.stop();
    osc = null;
  }
  put("play", "Play pitch");
}
function frequency(r) {
  return 220 * 2 ** (2 * r.y);
}
async function play() {
  if (osc) {
    stop();
    return;
  }
  const r = sample();
  if (!r || r.excluded.length) return;
  try {
    const token = ++audioRequest;
    context ??= new AudioContext();
    await context.resume();
    if (token !== audioRequest || r !== sample() || osc) return;
    const current = context.createOscillator(),
      gain = context.createGain(),
      t = context.currentTime;
    current.frequency.value = frequency(r);
    gain.gain.setValueAtTime(0, t);
    gain.gain.linearRampToValueAtTime(0.06, t + 0.02);
    gain.gain.linearRampToValueAtTime(0, t + 0.45);
    current.connect(gain).connect(context.destination);
    osc = current;
    current.onended = () => {
      current.disconnect();
      gain.disconnect();
      if (osc === current) {
        osc = null;
        put("play", "Play pitch");
      }
    };
    current.start(t);
    current.stop(t + 0.46);
    put("play", "Stop pitch");
  } catch {
    stop();
    put("message", "Audio unavailable. Use the flux readout.");
  }
}
on("tone", "click", play);
function select(i, announce = true) {
  if (!rows[i]) return;
  stop();
  index = i;
  const r = sample();
  put("message", "");
  put("probeHeading", "Selected sample · " + (i + 1) + " / " + rows.length);
  $("lookup").value = r.cadence;
  $("cursor").value = i;
  $("cursor").setAttribute("aria-valuetext", description(r));
  const focused = document.activeElement;
  $("prev").disabled = i === 0;
  $("next").disabled = i === rows.length - 1;
  const facts = $("facts");
  facts.replaceChildren();
  detail(facts, "TDB offset (days)", r.time);
  detail(
    facts,
    "Flux",
    r.flux === null ? "Missing" : r.flux + " " + meta.flux_unit,
  );
  detail(facts, "Source row", r.row);
  detail(facts, "Quality", r.quality);
  detail(facts, "Contribution", contribution(r)).id = "membership";
  $("tone").disabled = !!r.excluded.length;
  put("hz", r.excluded.length ? "Excluded" : frequency(r).toFixed(1) + " Hz");
  if (tableMode) ledger();
  else mark();
  if (
    focused.disabled &&
    ["prev", "next", "earlier", "later"].includes(focused.id)
  )
    $("cursor").focus();
  if (announce && document.activeElement !== $("cursor"))
    put("live", description(r));
}
on("cursor", "input", (e) => select(+e.target.value));
on("prev", "click", () => select(index - 1));
on("next", "click", () => select(index + 1));
on("jump", "submit", (e) => {
  e.preventDefault();
  const i = lookup.get($("lookup").value.trim());
  if (i === undefined) {
    put(
      "message",
      "No such cadence in this window. Still on " + sample().cadence + ".",
    );
    $("lookup").value = sample().cadence;
    $("lookup").select();
  } else select(i);
});
const panel = $("panel"),
  details = $("details");
function openPanel(title) {
  stop();
  put("panelTitle", title);
  details.replaceChildren();
  panel.showModal();
  $("panelTitle").focus();
}
on("close", "click", () => panel.close());
on("inspect", "click", () => {
  openPanel("Event evidence");
  if (sample()) element(details, "p", description(sample()) + ".");
  element(
    details,
    "p",
    measured
      ? "Central light loss of " +
          loss +
          ". This describes a window, without identifying the source of the dip."
      : status + ". A blank result cannot rule out a dip.",
  );
  const list = element(details, "dl");
  for (const key of Object.keys(names)) {
    const [a, b] = report.window.intervals_in_durations[key];
    detail(
      list,
      names[key] + " (" + a + " to " + b + " durations)",
      result.counts[key] + " used · median " + (medians[key] ?? "unavailable"),
    );
  }
  element(
    details,
    "p",
    "Flux in " +
      meta.flux_unit +
      ". Each band needs " +
      params.minimum +
      " eligible samples. Loss compares the centre median with the mean of the two outer medians.",
  );
  if (result.resampling_sd_ppm != null)
    element(
      details,
      "p",
      "Resampling SD " +
        result.resampling_sd_ppm.toPrecision(4) +
        " ppm across " +
        params.draws +
        " draws within bands. This spread omits correlated noise and systematic errors.",
    );
  element(details, "p", $("clock").textContent);
  element(details, "p", $("summary").textContent);
});
on("origin", "click", () => {
  openPanel("Source & method");
  const list = element(details, "dl");
  for (const [k, v] of Object.entries({
    Target: meta.target,
    Observation: meta.observation,
    Product: meta.product,
    Release: meta.release,
    Notes: meta.release_notes,
    Column: meta.flux_column,
    "Reference JD (TDB)": meta.reference_jd,
    "Source samples": report.total,
    Untimed: report.untimed,
    Method: report.method,
    "Resampling seed": params.seed,
    "Table SHA-256": report.fingerprint,
    "Source SHA-256": meta.source_sha256 ?? "Unavailable",
  }))
    detail(list, k, v);
  element(
    details,
    "p",
    "The view covers two supplied durations on either side of the centre. Nonzero quality and missing flux appear on the exclusion track. Untimed records cannot be located. Only this prepared table is evaluated. Separate case masks are not applied.",
  );
});
on("display", "click", () => {
  openPanel("Display");
  const label = element(details, "label", "Appearance");
  label.htmlFor = "theme";
  const selectTheme = element(details, "select");
  selectTheme.id = "theme";
  for (const t of ["night", "paper", "mono"])
    selectTheme.add(
      new Option(
        t === "mono" ? "Monochrome" : t === "paper" ? "Paper" : "Night",
        t,
      ),
    );
  selectTheme.value = theme;
  const toggle = element(details, "button", "Still mode");
  function refresh() {
    document.documentElement.dataset.theme = theme;
    document.documentElement.classList.toggle("still", still);
    toggle.setAttribute("aria-pressed", still);
    selectTheme.value = theme;
  }
  selectTheme.onchange = () => {
    theme = selectTheme.value;
    refresh();
  };
  toggle.onclick = () => {
    still = !still;
    refresh();
  };
  element(
    details,
    "p",
    "System reduced motion always takes priority. Display changes last until you reload.",
  );
  element(details, "button", "Reset display").onclick = () => {
    theme = "night";
    still = false;
    refresh();
  };
  refresh();
});
// Each entry names a real action, the evidence it needs and a follow-on task.
const tools = [
  [
    "J12",
    "Inspect an event",
    "Use the plot or table to select a cadence. Inspect event shows its contribution. Play pitch maps the lowest to highest eligible flux to 220–880 Hz on a logarithmic pitch scale. Constant flux plays 440 Hz.",
    "A08",
    "J08",
  ],
  [
    "A02",
    "Resolve a target",
    "Use ingest resolve with a dated local star catalogue and epoch to compare aliases and positions.",
    "A03",
  ],
  [
    "A03",
    "Import photometry",
    "Use ingest read with a SPOC light curve or a column map for CSV or FITS observations.",
    "A04",
    "J12",
  ],
  [
    "A04",
    "Check timestamps",
    "Use ingest read with --row to compare original and barycentric times before measurement.",
    "A08",
  ],
  [
    "A08",
    "Explain data gaps",
    "Use ingest read with --timeline on the original file to check quality, missing time and overlapping exclusions.",
    "A09",
    "J12",
  ],
  [
    "A09",
    "Check data integrity",
    "Use ingest check on a FITS product. Compare checksum verdicts before importing.",
    "A03",
  ],
  [
    "J08",
    "Record evidence",
    "Use case init and case revise with the prepared table to preserve a selection.",
    "N05",
  ],
  [
    "N05",
    "Replay a measurement",
    "Use case plan, execute and replay with a revision and supplied window to compare results.",
    "J12",
  ],
  [
    "I01",
    "Build a reference collection",
    "Use reference with a dated study manifest to group comparison evidence.",
    "I02",
    "I03",
  ],
  [
    "I02",
    "Compare labels",
    "Use reference compare on a study and periodic alerts to inspect disagreements.",
    "I03",
  ],
  [
    "I03",
    "Audit blind groups",
    "Check a study manifest and prepared tables for evidence shared across groups before evaluation.",
    "I01",
  ],
];
function explore() {
  openPanel("Explore tools");
  element(
    details,
    "p",
    "Local commands and related tasks. Use missing-light --help in a terminal for command options.",
  );
  const label = element(details, "label", "Find a tool");
  label.htmlFor = "search";
  const search = element(details, "input");
  search.type = "search";
  search.id = "search";
  const matches = element(details, "div");
  matches.setAttribute("aria-live", "polite");
  const stack = [];
  function show(entry) {
    matches.replaceChildren();
    if (entry) {
      const [id, title, description, ...links] = entry;
      element(matches, "button", "← Back").onclick = () => {
        const back = stack.pop();
        show(stack.at(-1));
        [...matches.querySelectorAll("button")]
          .find((node) => node.dataset.id === back[0])
          ?.focus();
      };
      element(matches, "h3", title + " · " + id);
      element(matches, "p", description);
      element(matches, "p", "Related tasks");
      for (const link of links) add(tools.find((item) => item[0] === link));
      matches.firstChild.focus();
    } else {
      const hits = tools.filter((item) =>
        item
          .slice(0, 3)
          .join(" ")
          .toLowerCase()
          .includes(search.value.trim().toLowerCase()),
      );
      if (!hits.length)
        element(
          matches,
          "p",
          "No matching tool. Try a task or a shorter phrase.",
        );
      for (const hit of hits) add(hit);
    }
  }
  function add(item) {
    const btn = element(matches, "button", item[1] + " · " + item[0]);
    btn.dataset.id = item[0];
    btn.onclick = () => {
      stack.push(item);
      show(item);
    };
  }
  search.oninput = () => {
    stack.length = 0;
    show();
  };
  show();
  search.focus();
}
on("tools", "click", explore);
try {
  overview();
  $("ready").hidden = false;
  select(index, false);
  mode(false);
  new ResizeObserver(draw).observe($("canvas"));
  $("loading").hidden = true;
} catch {
  $("ready").hidden = true;
  put(
    "loading",
    "Could not render this report. Recreate it from the prepared table in a current browser.",
  );
}
