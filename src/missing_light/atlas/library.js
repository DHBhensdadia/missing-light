// Return to a mounted reader or a verified local revision. No filesystem handles
// or imported content are stored in URLs or persistent browser storage.
function navigate(destination) {
  stash();
  page = destination;
  move();
}
$("edition").textContent = "Missing Light · Package " + book.version;
$("browseFamilies").onclick = () => visit("collections");
$("showEntries").onclick = () => {
  const open = $("register").hidden;
  $("register").hidden = !open;
  $("showEntries").setAttribute("aria-expanded", String(open));
  if (open) {
    $("register").focus({ preventScroll: true });
    $("register").scrollIntoView({ block: "nearest" });
  }
};
$("hideEntries").onclick = () => {
  $("register").hidden = true;
  $("showEntries").setAttribute("aria-expanded", "false");
  $("showEntries").focus();
};
function openSeries() {
  seriesOpen = true;
  navigate("study");
}
$("libraryLink").onclick = () => navigate("library");
$("trySeries").onclick = $("toStudy").onclick = openSeries;
$("loadReport").onclick = () => pick();
$("methods").onclick = () => visit("collections");

function showPage() {
  document.body.dataset.page = page;
  document.title =
    "Missing Light · " +
    {
      library: "Study library",
      workbench: "Observations",
      study: "Series A",
      atlas: "Method atlas",
    }[page];
  if (book.local) $("workbench").hidden = page !== "workbench";
  $("toStudy").hidden = !seriesOpen || page === "study";
  $("library").hidden = page !== "library";
  $("study").hidden = page !== "study";
  $("desk").hidden = page !== "atlas";
  $("trySeries").textContent = seriesOpen
    ? "Resume Series A →"
    : "Try Series A →";
  if (page === "library") register();
  if (page === "study") probe(sampleIndex);
  if (page === "atlas") requestAnimationFrame(paint);
  onLightingChange();
}

function saveReport(s) {
  savePlace({
    kind: "report",
    identity: s.digest,
    view: s.view,
    anchor: s.anchor,
    row: s.row,
  });
}
function register() {
  const rows = $("entries");
  rows.replaceChildren();
  for (const s of sessions.values()) {
    if (!s.ready) continue;
    const entry = node("div", null, "row entry");
    const title = node("div");
    title.append(
      node("strong", s.label),
      node(
        "p",
        shells[s.view].title +
          " · " +
          s.opened.toLocaleString() +
          (s.digest ? " · " + s.digest.slice(0, 12) : ""),
      ),
    );
    const actions = node("div", null, "cluster");
    const go = button("Resume", () => resume(s));
    go.id = "continue-" + s.id;
    actions.append(go);
    if (!s.demo && s.digest)
      actions.append(button("Save bookmark", () => saveReport(s)));
    entry.append(title, actions);
    rows.append(entry);
  }
  $("showEntries").hidden = !rows.childElementCount;
  $("showEntries").textContent =
    "Open studies (" + rows.childElementCount + ")";
  $("register").hidden =
    !rows.childElementCount ||
    $("showEntries").getAttribute("aria-expanded") !== "true";
  if (!rows.childElementCount)
    $("showEntries").setAttribute("aria-expanded", "false");
}
async function identity(bytes) {
  try {
    const hash = await crypto.subtle.digest("SHA-256", bytes);
    return Array.from(new Uint8Array(hash), (b) =>
      b.toString(16).padStart(2, "0"),
    ).join("");
  } catch {
    return null;
  }
}

function savePlace(fields) {
  const message = $("settings").open
    ? (v) => ($("saveStatus").textContent = v)
    : alertUser;
  try {
    const value = JSON.stringify({
      format: "missing-light/1",
      display: preferences(),
      ...fields,
    });
    const url = URL.createObjectURL(
      new Blob([value], { type: "application/json" }),
    );
    const link = node("a");
    link.download = "missing-light-" + fields.kind + ".json";
    link.href = url;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
    message(
      fields.kind === "report"
        ? "Check Downloads for the bookmark. Keep the original file. Notes and drafts are separate."
        : "Check Downloads for your " +
            (fields.kind === "display"
              ? "settings file."
              : "Series A bookmark."),
    );
  } catch {
    message(
      "Could not export. Check download permissions and retry. Your current work is still open.",
    );
  }
}
$("exportDisplay").onclick = () => savePlace({ kind: "display" });
$("saveStudy").onclick = () =>
  savePlace({
    kind: "series",
    identity: book.example.fingerprint,
    row: sampleIndex,
    ledger: $("ledger").open,
    calculation: $("calculation").open,
  });
$("restore").onclick = () => {
  cancelOpening();
  $("bookmarkFile").value = "";
  $("bookmarkFile").click();
};
function validPlace(p) {
  const d = p?.display;
  if (
    p?.format !== "missing-light/1" ||
    !["night", "mono", "paper"].includes(d?.theme) ||
    !["normal", "compact"].includes(d?.density) ||
    typeof d.still !== "boolean"
  )
    return false;
  if (p.kind === "display") return true;
  const row = Number.isSafeInteger(p.row) && p.row >= 0;
  if (p.kind === "series")
    return (
      p.identity === book.example.fingerprint &&
      row &&
      p.row < book.example.rows.length &&
      typeof p.ledger === "boolean" &&
      typeof p.calculation === "boolean"
    );
  return (
    p.kind === "report" &&
    typeof p.identity === "string" &&
    /^[a-f0-9]{64}$/.test(p.identity) &&
    typeof p.view === "string" &&
    Object.hasOwn(shells, p.view) &&
    (p.row === null || (row && p.view === "inspect")) &&
    (p.anchor === null ||
      (typeof p.anchor === "string" &&
        ids.some(
          (id) => tools[id].view === p.view && tools[id].anchor === p.anchor,
        )))
  );
}
$("bookmarkFile").onchange = async () => {
  const file = $("bookmarkFile").files[0];
  if (!file) return;
  const task = { origin: $("restore") };
  startOpening(task, "Reading bookmark…");
  try {
    if (file.size > 4096) throw Error();
    const p = JSON.parse(await file.text());
    if (pending !== task) return;
    if (!validPlace(p)) throw Error();
    finish(task);
    alertUser();
    if (p.kind === "report") {
      $("matchHint").textContent =
        shells[p.view].title +
        " · " +
        p.identity.slice(0, 12) +
        ". Choose the original HTML, even if renamed. We check the complete file before opening. This returns to the saved report section or inspection row. Drafts are separate.";
      $("locateFile").onclick = () => {
        $("relink").close();
        pick(p.view, p);
      };
      $("relink").showModal();
    } else if (p.kind === "series") {
      apply(p.display);
      sampleIndex = p.row;
      $("ledger").open = p.ledger;
      $("calculation").open = p.calculation;
      openSeries();
    } else {
      $("display").click();
      apply(p.display);
      $("saveStatus").textContent =
        "Display settings restored. Choose Undo changes to revert.";
    }
  } catch {
    if (pending !== task) return;
    finish(task);
    alertUser(
      "Cannot restore this bookmark. Check the file and revision. Open work is unchanged.",
    );
  }
};

function correction(raw) {
  const term = normalize(raw);
  if (term.length < 4 || term.includes(" ")) return "";
  const words = new Set(search.flatMap((t) => terms(t.name + " " + t.keys)));
  for (const w of words) {
    if (Math.abs(term.length - w.length) > 1) continue;
    let i = 0;
    while (i < w.length && w[i] === term[i]) i++;
    if (w.length === term.length) {
      if (
        w.slice(i + 1) === term.slice(i + 1) ||
        (term[i] === w[i + 1] &&
          term[i + 1] === w[i] &&
          w.slice(i + 2) === term.slice(i + 2))
      )
        return w;
    } else if (
      w.length > term.length
        ? w.slice(i + 1) === term.slice(i)
        : term.slice(i + 1) === w.slice(i)
    )
      return w;
  }
  return "";
}

function graphic(tag, attrs, parent) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
  parent.append(el);
  return el;
}
function collections() {
  const icons = [
    "M5 7h7l3 3h12v16H5z M9 15h14M9 20h8",
    "M2 16h8l3 7h6l3-7h8 M6 10h20 M6 27h20",
    "M2 18Q6 4 10 18T18 18T26 18T34 18 M10 6v20 M26 6v20",
    "M5 5h22v22H5z M5 12h22M5 20h22 M12 5v22 M20 5v22 M12 12l8 8M20 12l-8 8",
    "M2 25h28 M2 24C12 23 10 6 16 6S20 23 30 24 M16 6v19",
    "M2 22h28M6 22a10 10 0 0 1 20 0 M16 5v5 M5 10l4 4M27 10l-4 4",
    "M6 5h20v22H6z M10 11h12 M10 16h6 M13 21l3 3 7-8",
    "M3 11h21l-5-5m5 5-5 5M29 21H8l5-5m-5 5 5 5",
  ];
  const list = node("div", null, "familyList"),
    preview = node("div", null, "questions");
  const actions = {
    library: () => navigate("library"),
    study: () => (sessions.size ? shelf() : seriesOpen ? openSeries() : pick()),
    preferences: () => $("display").click(),
    atlas: () => $("query").focus(),
    transfer: () => {
      if (book.local) return bench.route("transfer");
      visit("N");
      find("portable");
    },
  };
  function choose(i) {
    for (const [j, b] of Array.from(list.children).entries())
      b.setAttribute("aria-pressed", String(i === j));
    preview.replaceChildren();
    for (const key of book.guide.families[i].pages) {
      const item = book.guide.pages[key];
      const jump = button("", actions[key] || (() => visit(key)), "question");
      jump.id = "page-" + key;
      jump.append(
        node("span", item.title),
        node("small", item.question),
        node("span", item.methods.length || "→", "code"),
      );
      preview.append(jump);
    }
  }
  book.guide.families.forEach((f, i) => {
    const btn = button("", () => choose(i));
    const icon = graphic(
      "svg",
      { "aria-hidden": "true", viewBox: "0 0 32 32" },
      btn,
    );
    graphic("path", { d: icons[i] }, icon);
    btn.append(node("span", f.name));
    list.append(btn);
  });
  choose(1);
  const bar = node("div", null, "cluster");
  bar.append(
    button("All methods · A–N", () => visit("all")),
    button("Pinned", () => visit("pins")),
    button("With open reports", () => visit("open")),
  );
  $("collections").append(list, preview, bar);
}

// Only the library has an optical illustration. It never consumes study data.
function instrument() {
  const canvas = $("optical"),
    scene = $("instrument");
  const pen = $("drawing");
  const body = graphic("g", { transform: "rotate(-22 340 250)" }, pen);
  for (let i = 0; i < 26; i++) {
    const x = 110 + i * 18,
      r = 132 - 16 * Math.cos(i * 0.55);
    graphic(
      "ellipse",
      { cx: x, cy: 250, rx: r * 0.44, ry: r, opacity: i % 5 ? 0.32 : 1 },
      body,
    );
  }
  graphic("path", { d: "M30 250H650", "stroke-dasharray": "8 7" }, body);
  let draw,
    raf = 0,
    last = 0,
    clock = 0,
    spin = 0,
    yaw = 0,
    pitch = 0,
    tilt = 0,
    gap = 0.46,
    closed = false,
    paused = false,
    drag = null,
    failed = false,
    limit = 1.65,
    slow = 0;
  function redraw() {
    if (raf || failed || document.hidden || page !== "library" || active)
      return;
    raf = requestAnimationFrame(frame);
  }
  function fallback() {
    failed = true;
    canvas.hidden = $("opticTools").hidden = true;
    pen.style.visibility = "visible";
    $("modeLabel").textContent = "Optical illustration · Outline";
  }
  function frame(now) {
    raf = 0;
    if (document.hidden || page !== "library" || active || failed) return;
    const w = scene.clientWidth,
      h = scene.clientHeight;
    if (!w || !h) return;
    const motion = !still() && !paused;
    const dt = last ? Math.min((now - last) * 0.001, 0.08) : 0;
    last = now;
    if (motion) clock += dt;
    if (motion && dt > 0.042 && ++slow >= 24) {
      limit = Math.max(0.72, limit * 0.75);
      slow = 0;
    }
    const ease = motion ? 1 - Math.exp(-9 * dt) : 1;
    gap += ((closed ? 0 : 0.46) - gap) * ease;
    spin += (yaw - spin) * ease;
    tilt += (pitch - tilt) * ease;
    const cut = Math.max(0, 1 - gap / 0.46);
    const ratio = Math.min(
      limit,
      devicePixelRatio,
      Math.sqrt(2400000 / (w * h)),
    );
    const desktop = innerWidth >= 820;
    const scale =
      Math.min(0.295, ((desktop ? 0.101 : 0.173) * w) / h) *
      (1 + 0.026 * Math.sin(clock * 0.36));
    try {
      draw ??= makeLight(canvas);
      draw(
        {
          t: clock,
          center: [desktop ? 0.702 : 0.5, 0.51],
          scale,
          turn: 0.89 + spin + 0.115 * Math.sin(clock * 0.32),
          roll: 0.38 + tilt + 0.08 * Math.sin(clock * 0.41),
          gap: gap < 0.002 ? 0 : gap,
          cut,
          trace: closed && gap < 0.002 ? 1 : 0,
          flash: 10,
          tone: 0,
          aim: [0, 0],
        },
        Math.round(w * ratio),
        Math.round(h * ratio),
      );
      pen.style.visibility = "hidden";
      $("opticTools").hidden = false;
      $("pause").hidden = still();
    } catch {
      fallback();
      return;
    }
    if (motion && !document.querySelector("dialog[open]")) redraw();
  }
  canvas.addEventListener("webglcontextlost", fallback);
  canvas.onpointerdown = (e) => {
    if (e.button !== 0) return;
    canvas.setPointerCapture(e.pointerId);
    drag = { x: e.clientX, y: e.clientY, yaw, pitch };
  };
  canvas.onpointermove = (e) => {
    if (!drag) return;
    yaw = drag.yaw + (e.clientX - drag.x) * 0.007;
    pitch = Math.max(
      -1.25,
      Math.min(1.25, drag.pitch + (e.clientY - drag.y) * 0.006),
    );
    redraw();
  };
  canvas.onlostpointercapture = () => (drag = null);
  $("turn").onclick = () => {
    yaw += Math.PI / 4;
    redraw();
  };
  $("section").onclick = () => {
    closed = !closed;
    $("section").textContent = closed ? "Explode" : "Cutaway";
    $("modeLabel").textContent = closed
      ? "Optical illustration · Ideal focus"
      : "Optical illustration";
    redraw();
  };
  $("pause").onclick = () => {
    paused = !paused;
    $("pause").textContent = paused ? "Play" : "Pause";
    redraw();
  };
  onLightingChange = redraw;
  for (const d of document.querySelectorAll("dialog"))
    d.addEventListener("close", redraw);
  new ResizeObserver(redraw).observe(scene);
  document.addEventListener("visibilitychange", redraw);
  reduced.addEventListener("change", redraw);
}
