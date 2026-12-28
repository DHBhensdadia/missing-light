// Local sessions only. The standalone atlas contains no engine connection.
const bench = (() => {
  const sections = [
    ["Observe", ["target", "inventory", "intake"]],
    ["Compare", ["baseline", "variability", "history"]],
    ["Signals", ["search", "fold", "sparse", "measure", "fit"]],
    [
      "Diagnose",
      ["field", "source", "discrimination", "coincidences", "challenge"],
    ],
    [
      "Validate",
      ["uncertainty", "reference", "trials", "recovery", "population"],
    ],
    ["Plan", ["forecast", "campaign", "instruments", "timing", "orbital"]],
    ["Review", ["model", "replay", "queue", "review"]],
    ["Communicate", ["export", "practice", "monitor"]],
    ["Run", ["estimate", "jobs", "transfer", "reproduce"]],
  ];
  const pages = book.guide.pages;
  const state = {
    current: "intake",
    parent: "",
    job: "",
    data: { sources: [], notes: [], runs: [], jobs: [] },
    busy: false,
    stop: false,
    republish: new Map(),
  };
  let token = location.hash.slice(1);
  try {
    if (token) sessionStorage.setItem("desk", token);
    else token = sessionStorage.getItem("desk") || "";
  } catch {}
  history.replaceState(history.state, "", location.pathname);
  const get = (id) => $(id).value;
  const shorten = (id) => id.slice(0, 10);
  const group = (...children) => {
    const el = node("div", null, "cluster");
    el.append(...children);
    return el;
  };
  function status(s) {
    $("jobNotice").textContent = s;
  }
  function warn(s) {
    $("labAlert").textContent = s;
    if (s) $("labAlert").scrollIntoView({ block: "nearest" });
  }
  async function work(f, message = "Checking local evidence…") {
    if (state.busy) return;
    state.busy = true;
    warn("");
    status(message);
    $("workbench").setAttribute("aria-busy", "true");
    const disabled = Array.from(
      $("workbench").querySelectorAll(
        "button:not(:disabled),input:not(:disabled),textarea:not(:disabled),select:not(:disabled)",
      ),
    ).filter((b) => b.id !== "pauseJob");
    for (const el of disabled) el.disabled = true;
    try {
      const result = await f();
      status(result || "");
    } catch (error) {
      warn(error.message);
      status("");
    } finally {
      state.busy = false;
      for (const el of disabled) el.disabled = false;
      $("workbench").removeAttribute("aria-busy");
    }
  }
  async function call(action, input = {}) {
    let r;
    try {
      r = await fetch("/work", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Study": token },
        credentials: "omit",
        body: JSON.stringify({ format: "study-workspace/1", action, input }),
      });
    } catch {
      throw Error(
        "Workspace disconnected. Reopen it with the same folder and verify saved work before retrying.",
      );
    }
    if (r.status === 403)
      throw Error(
        "Session expired. Use the private link from the current launcher.",
      );
    if (r.status === 413)
      throw Error(
        "Request too large. Use a smaller selection or the terminal workflow.",
      );
    const value = await r.json();
    if (!r.ok) throw Error(value.error || "Check the workspace request.");
    return value;
  }
  function option(list, value, title) {
    const item = node("option", title);
    item.value = value;
    list.append(item);
  }
  function field(parent, id, label, value = "", type = "text") {
    const box = node("label", label);
    let el;
    if (Array.isArray(type)) {
      el = node("select");
      for (const item of type)
        Array.isArray(item) ? option(el, ...item) : option(el, item, item);
    } else if (type === "textarea") el = node("textarea");
    else {
      el = node("input");
      el.type = type;
      if (type === "number") el.step = "any";
    }
    el.id = id;
    el.value = value;
    if (type === "checkbox") {
      box.prepend(el);
      box.className = "check";
    } else box.append(el);
    parent.append(box);
    return el;
  }
  function file(parent, id, label, accept, multiple = false) {
    const input = field(parent, id, label, "", "file");
    input.accept = accept;
    input.multiple = multiple;
    return input;
  }
  async function read(file) {
    if (!file) throw Error("Choose a file first.");
    if (file.size > 34 * 1024 ** 2)
      throw Error(
        "Use a file up to 34 MiB. The terminal tools support larger studies.",
      );
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () =>
        reject(Error("Cannot read that file. Choose it again."));
      reader.onload = () => resolve(reader.result.split(",")[1]);
      reader.readAsDataURL(file);
    });
  }
  async function files(id) {
    const chosen = [...$(id).files];
    if (chosen.reduce((n, f) => n + f.size, 0) > 34 * 1024 ** 2)
      throw Error("Choose up to 34 MiB at a time.");
    return Promise.all(chosen.map(read));
  }
  function save(name, data, binary = false) {
    const payload = binary
      ? Uint8Array.from(atob(data), (c) => c.charCodeAt(0))
      : JSON.stringify(data, null, 2);
    const url = URL.createObjectURL(
      new Blob([payload], { type: "application/octet-stream" }),
    );
    const a = node("a");
    a.download = name;
    a.href = url;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
    status("Download requested. Check your browser before closing.");
  }
  function block(parent, css = "fields") {
    const el = node("div", null, css);
    parent.append(el);
    return el;
  }
  function more(parent, title) {
    const d = node("details");
    d.append(node("summary", title));
    parent.append(d);
    return d;
  }
  function facts(parent, pairs) {
    const dl = node("dl", null, "facts");
    for (const [k, v] of pairs)
      dl.append(node("dt", k), node("dd", v ?? "Unavailable"));
    parent.append(dl);
  }
  function table(parent, label, headers, rows) {
    const wrap = block(parent, "scrollTable");
    wrap.tabIndex = 0;
    wrap.setAttribute("role", "region");
    wrap.setAttribute("aria-label", label);
    const t = node("table"),
      head = node("thead"),
      tr = node("tr"),
      body = node("tbody");
    headers.forEach((h) => tr.append(node("th", h)));
    head.append(tr);
    t.append(head, body);
    wrap.append(t);
    for (const row of rows) {
      const tr = node("tr");
      for (const val of row) {
        const td = node("td");
        if (val instanceof Node) td.append(val);
        else td.textContent = val ?? "—";
        tr.append(td);
      }
      body.append(tr);
    }
    return body;
  }
  function chart(parent, title, w = 780, h = 210) {
    const viewport = block(parent, "chartWindow");
    const svg = graphic(
      "svg",
      {
        viewBox: "0 0 " + w + " " + h,
        class: "diagram",
        role: "img",
        "aria-label": title,
      },
      viewport,
    );
    if (h > 60) {
      const enlarge = button(
        "Enlarge plot",
        () => {
          const large = viewport.classList.toggle("enlarged");
          enlarge.textContent = large ? "Fit plot" : "Enlarge plot";
          enlarge.setAttribute("aria-pressed", String(large));
          if (large) {
            viewport.tabIndex = 0;
            viewport.focus({ preventScroll: true });
          } else {
            viewport.removeAttribute("tabindex");
            viewport.scrollLeft = 0;
          }
        },
        "textLink plotSize",
      );
      enlarge.setAttribute("aria-pressed", "false");
      parent.append(enlarge);
    }
    return (tag, attrs, txt) => {
      const n = graphic(tag, attrs, svg);
      if (txt) n.textContent = txt;
      return n;
    };
  }
  function decimal(id) {
    const raw = get(id).trim();
    if (!raw || !Number.isFinite(Number(raw)))
      throw Error("Fill in the numeric fields with finite values.");
    return Number(raw);
  }
  function need() {
    if (!state.parent)
      throw Error("Choose a saved observation or import one first.");
    return state.parent;
  }
  function sourceLabel(s) {
    return (
      s.target +
      " · " +
      s.label +
      " / " +
      shorten(s.id) +
      (s.ready ? "" : " · Audit only")
    );
  }
  async function refresh() {
    state.data = await call("register");
    state.review = (await call("review", { op: "index" })).studies;
    state.diagnostics = await call("diagnostic", { operation: "index" });
    const list = $("revisionChoice");
    list.replaceChildren();
    option(list, "", "Choose a saved observation");
    for (const s of state.data.sources) option(list, s.id, sourceLabel(s));
    list.value = state.parent;
    if (!list.value) state.parent = "";
    for (const update of state.republish.values()) update();
  }
  function route(k) {
    if (state.busy && page === "workbench") return;
    state.current = k;
    const entries = sections.flatMap((s) => s[1]);
    $("task").textContent = pages[k].title;
    $("leaf").textContent =
      "Local workspace  /  " + String(entries.indexOf(k) + 1).padStart(2, "0");
    for (const key of entries) {
      $("task-" + key).hidden = key !== k;
      $("station-" + key).setAttribute("aria-current", String(key === k));
    }
    $("stationChoice").value = k;
    state.signals.enter(k);
    state.syncCase?.(k);
    $("revisionChoice").closest("label").hidden = [
      "field",
      "source",
      "coincidences",
      "challenge",
      "uncertainty",
      "reference",
      "trials",
      "recovery",
      "population",
      "model",
      "replay",
      "queue",
      "review",
      "export",
      "practice",
      "monitor",
      "forecast",
      "campaign",
      "instruments",
      "timing",
      "orbital",
    ].includes(k);
    const targets = pages[k].methods.length
      ? pages[k].methods
      : ["N01", "N02", "G01", "J10"];
    $("labMethods").replaceChildren(
      ...targets.map((id) =>
        button(id + " · " + tools[id].name, () => select(id)),
      ),
    );
    $("methodRoutes").open = false;
    warn("");
    status("");
    if (page !== "workbench") navigate("workbench");
    $("task").focus({ preventScroll: true });
    const rail = $("stations"),
      active = $("station-" + k);
    if (rail.clientHeight && rail.scrollHeight > rail.clientHeight) {
      const delta =
        active.getBoundingClientRect().top - rail.getBoundingClientRect().top;
      if (delta < 0 || delta + active.offsetHeight > rail.clientHeight)
        rail.scrollTop += delta - rail.clientHeight / 2;
    }
    scrollTo(0, 0);
  }
  function task(key) {
    return $("task-" + key);
  }
  function submit(title, fn, id, primary = false) {
    const b = button(title, () => work(fn), primary ? "bright" : "");
    if (id) b.id = id;
    return b;
  }
  function setup() {
    for (const [section, keys] of sections) {
      $("stations").append(node("span", section, "eyebrow"));
      for (const key of keys) {
        const b = button(pages[key].title, () => route(key));
        b.id = "station-" + key;
        $("stations").append(b);
        option($("stationChoice"), key, pages[key].title);
        const area = node("div", null, "sheet");
        area.id = "task-" + key;
        area.hidden = true;
        $("paperwork").append(area);
      }
    }
    $("stationChoice").onchange = (e) => route(e.target.value);
    $("toShelf").onclick = () => navigate("library");
    $("revisionChoice").onchange = () =>
      work(async () => {
        state.parent = get("revisionChoice");
        await refresh();
        return state.parent
          ? "Selected revision " + shorten(state.parent)
          : "No observation selected.";
      });
    $("refreshLab").onclick = () => work(refresh);
    const launch = button("Workspace", () => route(state.current));
    launch.id = "workLink";
    $("methods").before(launch);
    const start = button("Open workspace →", () => route("intake"), "bright");
    start.id = "startLab";
    $("loadReport").classList.remove("bright");
    $("loadReport").before(start);
    document.querySelector(".introductionDesk p").textContent =
      "Inspect an observation, compare reductions or resume a local study.";
    document.querySelector(".footnote").firstChild.textContent =
      "Local engine ";
    const ui = {
      state,
      pages,
      group,
      work,
      call,
      route,
      get,
      shorten,
      option,
      field,
      file,
      files,
      read,
      save,
      block,
      more,
      facts,
      table,
      chart,
      decimal,
      need,
      sourceLabel,
      refresh,
      task,
      submit,
      status,
      warn,
    };
    acquisition(ui);
    analyses(ui);
    operations(ui);
    productReaders(ui);
    state.signals = signalDesk(ui);
    diagnosticDesk(ui);
    reviewDesk(ui);
    work(refresh);
  }
  return { state, route, setup, sections };
})();
function labMethod(area, id) {
  for (const key of bench.sections.flatMap((s) => s[1])) {
    if (book.guide.pages[key].methods.includes(id))
      area.append(
        button(
          "Open " + book.guide.pages[key].title,
          () => bench.route(key),
          "bright",
        ),
      );
  }
}
