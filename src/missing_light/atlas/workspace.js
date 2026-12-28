"use strict";
const $ = (id) => document.getElementById(id);
const book = JSON.parse($("catalog").textContent);
const { tools, topics, inputs, commands, shells } = book;
let page = "library",
  seriesOpen = false,
  onLightingChange = () => {};
const ids = Object.keys(tools);
const pinned = new Set();
const sessions = new Map();
const reduced = matchMedia("(prefers-reduced-motion: reduce)");
const root = document.documentElement;
const still = () => reduced.matches || $("still").checked;
let active = null,
  ticket = 0,
  pending = null;
let filter = "A",
  selected = "",
  query = "",
  trail = [];
const initial = { theme: "night", density: "normal", still: false };
function node(tag, text, cls) {
  const e = document.createElement(tag);
  if (text != null) e.textContent = text;
  if (cls) e.className = cls;
  return e;
}
function button(text, action, cls) {
  const b = node("button", text, cls);
  b.onclick = action;
  return b;
}
function alertUser(message = "") {
  $("issue").textContent = message;
  $("alerts").hidden = !message;
  if (message && !active) $("alerts").scrollIntoView({ block: "nearest" });
}
$("dismiss").onclick = () => alertUser();
function preferences() {
  return {
    theme: $("theme").value,
    density: $("density").value,
    still: $("still").checked,
  };
}
function apply(p) {
  $("theme").value = root.dataset.theme = p.theme;
  $("density").value = root.dataset.density = p.density;
  $("still").checked = p.still;
  root.toggleAttribute("data-still", p.still);
  onLightingChange();
  paint();
  if (still()) positionDial();
}
let prior;
$("display").onclick = () => {
  cancelOpening();
  $("saveStatus").textContent = "";
  prior = preferences();
  $("settings").showModal();
};
for (const key of Object.keys(initial))
  $(key).onchange = () => apply(preferences());
$("reset").onclick = () => apply(initial);
$("undo").onclick = () => apply(prior);
document
  .querySelectorAll("[data-close]")
  .forEach((b) => (b.onclick = () => b.closest("dialog").close()));
function normalize(s) {
  return s
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
}
const stop = new Set(
  "a an are can do did does for how i in is my of on or the to we what why with".split(
    " ",
  ),
);
const terms = (s) =>
  normalize(s)
    .split(" ")
    .filter((w) => w && !stop.has(w));
const search = ids.map((id) => {
  const t = tools[id];
  return {
    id,
    name: normalize(t.name),
    keys: normalize(t.keywords + " " + t.command),
    body: normalize(t.action + " " + topics[id[0]].name),
  };
});
function matches(s) {
  const phrase = normalize(s);
  const words = terms(s);
  const result = [];
  for (const { id, name, keys, body } of search) {
    if (id.toLowerCase() === phrase.replaceAll(" ", "")) return [id];
    if (!phrase) continue;
    const exact = (text, w) => (" " + text + " ").includes(" " + w + " ");
    let score =
      phrase === name
        ? 1000
        : exact(keys, phrase)
          ? 160
          : exact(name, phrase)
            ? 140
            : name.includes(phrase)
              ? 70
              : 0;
    for (const w of words) {
      const v = exact(name, w)
        ? 12
        : exact(keys, w)
          ? 10
          : exact(body, w)
            ? 4
            : w.length < 3
              ? 0
              : name.includes(w)
                ? 3
                : keys.includes(w)
                  ? 2
                  : body.includes(w)
                    ? 1
                    : 0;
      if (!v) {
        score = 0;
        break;
      }
      score += v;
    }
    if (score > 0) result.push({ id, score });
  }
  return result.sort((a, b) => b.score - a.score).map((r) => r.id);
}
function relevant(id) {
  return (
    !!tools[id].view &&
    [...sessions.values()].some((s) => s.ready && s.view === tools[id].view)
  );
}
function group(key) {
  if (book.guide.pages[key]) return book.guide.pages[key].methods;
  if (key === "collections") return [];
  if (key === "all") return ids;
  if (key === "pins") return [...pinned];
  if (key === "open") return ids.filter(relevant);
  if (key.startsWith("view:"))
    return ids.filter((id) => tools[id].view === key.slice(5));
  return ids.filter((id) => id[0] === key);
}
const filters = {
  all: ["All tools", "≡"],
  pins: ["Pinned", "☆"],
  open: ["With open reports", "↗"],
};
const groupTitle = (key) =>
  key === "collections"
    ? "Collections"
    : book.guide.pages[key]?.title ||
      topics[key]?.name ||
      filters[key]?.[0] ||
      shells[key.slice(5)].title;
function navigation() {
  const key = selected ? selected[0] : query ? "" : filter;
  $("browse").textContent = key
    ? "Browse · " + groupTitle(key)
    : "Browse questions";
  for (const k of [...Object.keys(filters), ...Object.keys(topics)]) {
    const b = $("group-" + k);
    b.children[2].textContent = String(group(k).length);
    b.setAttribute("aria-current", String(k === key));
    b.hidden = k === "open" && !sessions.size;
  }
}
function visit(key) {
  stash();
  page = "atlas";
  filter = key;
  selected = query = "";
  $("browse").setAttribute("aria-expanded", "false");
  trail = [];
  move();
}
for (const k of [...Object.keys(filters), ...Object.keys(topics)]) {
  const b = button("", () => visit(k));
  b.id = "group-" + k;
  b.append(
    node("span", filters[k]?.[1] || k),
    node("span", groupTitle(k)),
    node("span"),
  );
  $(filters[k] ? "shortcuts" : "topics").append(b);
}
$("browse").onclick = () => {
  const b = $("browse");
  b.setAttribute(
    "aria-expanded",
    String(b.getAttribute("aria-expanded") !== "true"),
  );
};
const saved = new Map();
let revision = 0,
  sequence = 0;

document.querySelector(".skip").onclick = (e) => {
  e.preventDefault();
  $(page === "atlas" ? "results" : page).focus();
};
function stash() {
  const state = {
    page,
    filter,
    selected,
    query,
    trail,
    y: scrollY,
    focus: document.activeElement?.id,
    expanded: [...document.querySelectorAll("#content details")].map(
      (d) => d.open,
    ),
  };
  saved.set(revision, state);
}
function move() {
  cancelOpening();
  revision = ++sequence;
  history.pushState({ atlas: revision }, "");
  render();
  orient();
}
function orient() {
  if (page !== "atlas" || (filter === "collections" && !selected && !query)) {
    const el = page === "atlas" ? $("query") : $(page);
    el.focus({ preventScroll: true });
    scrollTo(0, 0);
    return;
  }
  $("heading").focus({ preventScroll: true });
  if (
    !selected &&
    innerWidth > 865 &&
    innerHeight > 620 &&
    $("results").getBoundingClientRect().height > 0 &&
    $("results").offsetTop < innerHeight * 0.75
  )
    scrollTo(0, 0);
  else $("results").scrollIntoView({ block: "start", behavior: "instant" });
}
function select(id, source) {
  stash();
  if (source) saved.get(revision).focus = source;
  if (page !== "atlas") {
    page = "atlas";
    query = "";
    filter = "collections";
    selected = "";
    trail = [];
  }
  trail = [...trail, selected || "index"];
  selected = id;
  move();
}
$("back").onclick = () => history.back();
history.scrollRestoration = "manual";
history.replaceState({ atlas: 0 }, "");
addEventListener("popstate", (e) => {
  cancelOpening();
  if (e.state?.atlas === undefined || e.state.atlas === revision) return;
  const old = saved.get(e.state.atlas);
  if (!old) return;
  stash();
  if (active) leave();
  revision = e.state.atlas;
  ({ page, filter, selected, query, trail } = old);
  render();
  document
    .querySelectorAll("#content details")
    .forEach((d, i) => (d.open = old.expanded[i]));
  const focus = $(old.focus);
  (focus?.getClientRects().length
    ? focus
    : page === "atlas"
      ? $("query")
      : $(page)
  ).focus({ preventScroll: true });
  scrollTo(0, old.y);
});
function result(id, related = false) {
  const t = tools[id],
    key = "tool-" + id;
  const row = button("", () => select(id, key), "item");
  row.id = key;
  const name = node("span", t.name);
  if (related) name.append(node("span", t.action, "desc"));
  else if (relevant(id)) name.append(node("span", "Report open", "desc"));
  const icon = node("span", "→", "arrow");
  icon.setAttribute("aria-hidden", "true");
  row.append(node("span", id, "code"), name, icon);
  return row;
}
function reference(key) {
  const d = node("details");
  const entry = commands[key];
  const code = node("code", entry.command);
  const action = button("Copy help command", async () => {
    try {
      await navigator.clipboard.writeText(entry.command);
      action.textContent = "Copied";
    } catch {
      const range = document.createRange();
      range.selectNodeContents(code);
      const sel = getSelection();
      sel.removeAllRanges();
      sel.addRange(range);
      action.textContent = "Selected · copy manually";
    }
  });
  d.append(node("summary", "Command reference"), node("pre", entry.help));
  const line = node("div", null, "row details-line");
  line.append(code, action);
  return [line, d];
}
function detail(id) {
  const t = tools[id],
    area = $("content");
  $("location").textContent =
    [...trail.filter((i) => i !== "index").slice(-3), id].join(" → ") +
    "   /   " +
    t.level;
  $("heading").textContent = t.name;
  area.append(node("p", t.action, "lead"));
  const route = node("section", null, "route");
  if (book.guide.pages.curve.methods.includes(id)) {
    route.append(
      button("Open Series A · simulation", openSeries, "bright"),
      node(
        "p",
        "Trace one event by exposure. For multiple events, use a matching report below.",
      ),
    );
  } else if (book.local) labMethod(route, id);
  if (t.view) {
    const live = [...sessions.values()].filter(
      (s) => s.view === t.view && s.ready,
    );
    route.append(node("h3", shells[t.view].title));
    if (live.length) {
      route.append(
        node(
          "p",
          "Jump to this part of an open report. Some checks need a particular mode or additional evidence.",
        ),
      );
      for (const s of live) {
        const jump = button(
          "Go to " + s.label,
          () => resume(s, t.anchor),
          "primary",
        );
        jump.id = "jump-" + s.id;
        route.append(jump);
      }
    } else {
      route.append(
        node(
          "p",
          "Open a matching HTML report to inspect this step, or prepare one with the inputs below.",
        ),
      );
      const choose = button("Choose report", () => pick(t.view), "primary");
      choose.id = "choose";
      route.append(choose);
      if (t.view === "inspect")
        route.append(button("Try simulated data", example));
    }
  }
  route.append(
    node("h3", "Required inputs"),
    node("p", inputs[t.command]),
    node("p", "Run in a local terminal. This command only shows usage."),
    ...reference(t.command),
  );
  if (t.command === "case.replay") {
    route.append(
      node("h3", "Protect the working database"),
      node(
        "p",
        "Save one database and keep its checksum separately. Restore to a new file before replaying the run.",
      ),
      ...reference("snapshot.create"),
      ...reference("snapshot.verify"),
      ...reference("snapshot.restore"),
    );
  }
  if (t.command === "review.attach") {
    route.append(
      node("h3", "Before sharing"),
      node(
        "p",
        "Preview a paired signal for the team or public. Check which notes travel with the profile before saving a local copy.",
      ),
      ...reference("review.export"),
      node(
        "p",
        "After an interruption, confirm that the coordinator recorded the saved copy.",
      ),
      ...reference("review.verify"),
    );
  }
  if (t.command === "classify.fit" || t.command.startsWith("jobs.")) {
    route.append(
      node("h3", "Portable training"),
      node("p", "Prepare a separate training request for a second machine."),
      ...reference("training.prepare"),
    );
  }
  area.append(route, node("h3", "Follow the evidence"));
  t.related.forEach((k) => area.append(result(k, true)));
}
function pinLabel() {
  $("pin").textContent = pinned.has(selected) ? "★ Pinned" : "☆ Pin";
  $("pin").setAttribute("aria-pressed", String(pinned.has(selected)));
}
$("pin").onclick = () => {
  if (pinned.has(selected)) pinned.delete(selected);
  else pinned.add(selected);
  pinLabel();
  navigation();
};
function render() {
  showPage();
  if (page !== "atlas") return;
  navigation();
  const browsing = filter === "collections" && !selected && !query;
  $("collections").hidden = !browsing;
  $("desk").querySelector(".workspace").hidden = browsing;
  if (browsing) {
    $("query").value = "";
    $("clear").hidden = true;
    positionDial();
    return;
  }
  if ($("query").value !== query) $("query").value = query;
  $("clear").hidden = !query;
  $("back").hidden = !trail.length;
  $("pin").hidden = !selected;
  $("content").replaceChildren();
  if (selected) {
    pinLabel();
    detail(selected);
    $("status").textContent = "";
  } else {
    const list = query ? matches(query) : group(filter);
    const label = list.length + " tool" + (list.length === 1 ? "" : "s");
    $("location").textContent =
      (query ? "Search" : groupTitle(filter)) + "   /   " + label;
    $("heading").textContent = query
      ? list.length
        ? "Search results"
        : "No matching tools"
      : book.guide.pages[filter]?.question ||
        topics[filter]?.question ||
        groupTitle(filter);
    $("status").textContent =
      label + " in " + (query ? "search" : groupTitle(filter));
    if (!list.length) {
      const proposal = correction(query);
      if (proposal)
        $("content").append(
          button("Search for “" + proposal + "”", () => {
            find(proposal);
            $("query").focus();
          }),
        );
      $("content").append(
        node(
          "p",
          query
            ? "Try a shorter phrase such as “missed signal”, an acronym like BLS or a tool ID."
            : filter === "pins"
              ? "Choose a tool and select Pin to keep it here for this session."
              : "Open a report to find connected tools.",
        ),
        button("Browse all tools", () => visit("all")),
      );
    }
    for (const id of list) $("content").append(result(id));
  }
  positionDial();
}
function find(s) {
  cancelOpening();
  if (selected || trail.length) {
    stash();
    selected = "";
    trail = [];
    revision = ++sequence;
    history.pushState({ atlas: revision }, "");
  }
  query = s.trim();
  render();
}
$("query").oninput = (e) => {
  const raw = e.target.value;
  find(raw);
  e.target.value = raw;
};
$("query").onkeydown = (e) => {
  if (e.key === "Enter" && query) {
    const id = matches(query)[0];
    if (id) select(id, "query");
  }
};
$("clear").onclick = () => {
  find("");
  $("query").focus();
};
$("home").onclick = () => {
  if (active) leave();
  navigate("library");
  scrollTo(0, 0);
  $("home").focus();
};

// Reports remain mounted until explicitly closed. No observation enters browser history.
const MAX_BYTES = 32 * 1024 * 1024;
let expected,
  atlasScroll = 0,
  atlasFocus = null;
let requiredPlace = null;
function pick(view, place = null) {
  requiredPlace = place;
  cancelOpening();
  expected = view;
  $("file").value = "";
  $("file").click();
}
$("open").onclick = () => pick();
$("more").onclick = () => {
  $("shelf").close();
  pick();
};
function startOpening(s, message) {
  pending = s;
  $("open").setAttribute("aria-busy", "true");
  $("opening").hidden = false;
  $("progress").textContent = message;
  s.timer = setTimeout(() => failure(s), 15000);
}
function cancelOpening(restoreFocus = false) {
  const s = pending;
  if (!s) return;
  finish(s);
  if (s.reader) s.reader.abort();
  if (s.frame) {
    sessions.delete(s.frame);
    s.frame.remove();
  }
  if (restoreFocus) {
    const target =
      s.origin?.isConnected &&
      s.origin !== document.body &&
      s.origin.getClientRects().length
        ? s.origin
        : active
          ? $("return")
          : $("open");
    target.focus({ preventScroll: true });
  }
}
$("cancel").onclick = () => cancelOpening(true);
addEventListener("keydown", (event) => {
  if (event.key === "Escape" && pending) cancelOpening(true);
});
$("file").onchange = () => {
  const file = $("file").files[0],
    view = expected,
    place = requiredPlace;
  if (!file) return;
  cancelOpening();
  alertUser();
  if (atCapacity()) return;
  if (!file.name.toLowerCase().endsWith(".html") || file.size > MAX_BYTES) {
    alertUser(
      "Choose a Missing Light HTML report up to 32 MiB. Larger reports can be opened separately.",
    );
    return;
  }
  const reader = new FileReader();
  const task = { reader, origin: document.activeElement };
  startOpening(task, "Reading local report…");
  reader.onerror = () => {
    if (pending === task) failure(task);
  };
  reader.onload = async () => {
    if (pending !== task) return;
    const digest = await identity(reader.result);
    if (pending !== task) return;
    finish(task);
    if (place && digest !== place.identity) {
      alertUser(
        "Report does not match the bookmark. Your open work is unchanged. Restore the bookmark and choose the original file.",
      );
      return;
    }
    try {
      const text = new TextDecoder("utf-8", { fatal: true })
        .decode(reader.result)
        .replace(/\r\n/g, "\n");
      for (const [key, shell] of Object.entries(shells)) {
        if (!text.startsWith(shell.head) || !text.endsWith(shell.tail))
          continue;
        if (view && view !== key) {
          alertUser(
            "This is a " +
              shell.title +
              " report. Choose " +
              shells[view].title +
              " for this tool, or use Open report to inspect it separately.",
          );
          return;
        }
        const raw = text.slice(shell.head.length, -shell.tail.length);
        const data = JSON.parse(raw);
        if (
          !data ||
          typeof data !== "object" ||
          Array.isArray(data) ||
          raw.includes("<")
        )
          break;
        // Preserve original numeric precision. Never insert supplied markup into a document.
        const anchor =
          view && tools[selected]?.view === key ? tools[selected].anchor : null;
        if (
          place &&
          place.row !== null &&
          (key !== "inspect" ||
            !Array.isArray(data.rows) ||
            place.row >= data.rows.length)
        )
          break;
        openReport(
          key,
          file.name,
          raw,
          place ? place.anchor : anchor,
          false,
          task.origin,
          digest,
          place?.row,
          place?.display,
        );
        return;
      }
      alertUser(
        "Unrecognised report or changed layout. Regenerate it with this version and choose the new HTML file. Original reports stay unchanged.",
      );
    } catch {
      cancelOpening();
      alertUser("Cannot read that report. Check the local file and try again.");
    }
  };
  try {
    reader.readAsArrayBuffer(file);
  } catch {
    failure(task);
  }
};
function example() {
  cancelOpening();
  const s = [...sessions.values()].find((s) => s.demo);
  if (s) resume(s);
  else
    openReport(
      "inspect",
      "Simulated star",
      JSON.stringify(book.example).replaceAll("<", "\\u003c"),
      null,
      true,
    );
}

function atCapacity() {
  if (sessions.size >= 6) {
    alertUser(
      "Six reports are open. Save any drafts, then close a report before opening another.",
    );
    return true;
  }
  return false;
}
function openReport(
  view,
  name,
  raw,
  anchor,
  demo = false,
  origin = document.activeElement,
  digest = null,
  row = null,
  display = null,
) {
  if (atCapacity()) return;
  const { head, tail } = shells[view];
  const frame = node("iframe");
  const label = ++ticket + " · " + name;
  const s = {
    display,
    digest,
    row: demo ? sampleIndex : row,
    opened: new Date(),
    id: ticket,
    view,
    label,
    frame,
    ready: false,
    demo,
    anchor,
    origin,
  };
  frame.title = label;
  frame.inert = true;
  frame.setAttribute(
    "sandbox",
    "allow-scripts allow-modals allow-downloads allow-forms",
  );
  const page =
    head
      .replaceAll(" autofocus", "")
      .replace("script-src ", "script-src " + book.bridgeHash + " ")
      .replace("<body>", () => "<body><script>" + book.bridge + "<\/script>") +
    raw +
    tail;
  sessions.set(frame, s);
  startOpening(s, "Opening " + shells[view].title + "…");
  $("readers").append(frame);
  // Establish the child viewport before its synchronous plot routines run.
  if (!frame.clientWidth || !frame.clientHeight) {
    failure(s);
    return;
  }
  frame.srcdoc = page;
}
function finish(s) {
  clearTimeout(s.timer);
  if (pending === s) {
    pending = null;
    $("open").removeAttribute("aria-busy");
    $("opening").hidden = true;
  }
}
function failure(s) {
  if (pending === s) cancelOpening(true);
  else if (!s.ready) return;
  alertUser(
    "This report could not be displayed reliably. Check the original in its own window and regenerate from the saved inputs.",
  );
}
window.addEventListener("message", (e) => {
  const s = [...sessions.values()].find(
    (s) => s.frame.contentWindow === e.source,
  );
  if (!s || !e.data) return;
  if (
    s.view === "inspect" &&
    e.data.event === "position" &&
    active === s &&
    Number.isSafeInteger(e.data.row) &&
    e.data.row >= 0
  ) {
    s.row = e.data.row;
    if (s.demo && seriesOpen && book.example.rows[s.row]) sampleIndex = s.row;
  }
  if (e.data.event === "ready" && !s.ready && pending === s) {
    finish(s);
    s.ready = true;
    $("reports").hidden = false;
    if (s.display) apply(s.display);
    resume(s, s.anchor, s.origin);
  }
  if (e.data.event === "error") failure(s);
  if (e.data.event === "bookmark" && active === s)
    alertUser(
      "To save a bookmark, open the original report directly. The atlas holds your place while this tab stays open.",
    );
  if (e.data.event === "unavailable" && active === s) {
    alertUser(
      "This step is unavailable in the current report state. Check the selected mode, any open dialog and required evidence.",
    );
  }
});
function resume(s, anchor = null, origin = document.activeElement) {
  cancelOpening();
  if (!s.ready) return;
  alertUser();
  if (!active) {
    atlasScroll = scrollY;
    atlasFocus = origin;
  }
  active = s;
  onLightingChange();
  $("desk").hidden =
    $("library").hidden =
    $("study").hidden =
    $("display").hidden =
      true;
  $("return").textContent =
    page === "workbench"
      ? "← Workspace"
      : page === "atlas"
        ? "← Atlas"
        : page === "study"
          ? "← Series A"
          : "← Library";
  $("stage").inert = $("return").hidden = false;
  document.body.classList.add("reading");
  $("active").textContent = s.label;
  $("active").title = s.label;

  if (book.local) $("workbench").hidden = true;
  $("context").hidden = $("active").hidden = false;
  for (const r of sessions.values()) r.frame.inert = r !== s;
  // A newly loaded sandbox cannot always take focus from its parent after
  // the file picker closes. Hand it focus before requesting a specific control.
  if (anchor) s.frame.focus({ preventScroll: true });
  else $("return").focus();
  requestAnimationFrame(() => {
    if (active !== s) return;
    if (anchor) s.anchor = anchor;
    s.frame.contentWindow.postMessage(
      {
        event: "locate",
        anchor,
        still: still(),
        row:
          s.view === "inspect"
            ? s.demo && seriesOpen
              ? sampleIndex
              : s.row
            : null,
      },
      "*",
    );
  });
}
function leave() {
  cancelOpening();
  active = null;
  document.body.classList.remove("reading");
  $("stage").inert =
    $("return").hidden =
    $("context").hidden =
    $("active").hidden =
      true;
  $("display").hidden = false;
  const priorId = atlasFocus?.id;
  render();
  const current = priorId ? $(priorId) : null;
  (current && current.getClientRects().length
    ? current
    : page === "atlas"
      ? document.querySelector("#content .primary") || $("query")
      : $(page)
  ).focus({ preventScroll: true });
  scrollTo(0, atlasScroll);
  alertUser();
}
$("return").onclick = leave;
$("context").onclick = () => {
  const view = active.view;
  leave();
  visit("view:" + view);
};
let closing = null;
function shelf() {
  cancelOpening();
  const list = $("shelfList");
  list.replaceChildren();
  for (const s of sessions.values()) {
    if (!s.ready) continue;
    const r = node("section");
    r.append(
      node("strong", s.label),
      node("p", shells[s.view].title),
      button("Resume", () => {
        $("shelf").close();
        resume(s);
      }),
      button("Close", () => {
        closing = s;
        $("discard").showModal();
      }),
    );
    if (!s.demo && s.digest)
      r.append(
        button("Save bookmark", () => {
          $("shelf").close();
          saveReport(s);
        }),
      );
    list.append(r);
  }
  if (!$("shelf").open) $("shelf").showModal();
}
$("reports").onclick = shelf;
$("remove").onclick = () => {
  $("discard").close();
  const s = closing;
  sessions.delete(s.frame);
  s.frame.remove();
  if (s === active) leave();
  if (!active) render();
  if (!sessions.size) {
    $("shelf").close();
    $("reports").hidden = true;
    (page === "library" ? $("loadReport") : $("open")).focus();
  } else {
    shelf();
    $("shelf").querySelector("button").focus();
  }
};
addEventListener("beforeunload", (e) => {
  if (
    [...sessions.values()].some((s) => ["review", "folio"].includes(s.view))
  ) {
    e.preventDefault();
    e.returnValue = true;
  }
});

// A fourteen-position index around a stylised limb. No observed quantities are plotted.
const canvas = $("limb"),
  ctx = canvas.getContext("2d");
let base,
  geometry,
  index = 0,
  animation = 0;
function paint() {
  const w = canvas.clientWidth,
    h = canvas.clientHeight;
  if (!w || !h || !ctx) return;
  const scale = Math.min(devicePixelRatio, 1.5);
  const theme = root.dataset.theme;
  if (
    geometry &&
    geometry.w === w &&
    geometry.h === h &&
    geometry.scale === scale &&
    geometry.theme === theme
  )
    return;
  const width = (canvas.width = Math.round(w * scale)),
    height = (canvas.height = Math.round(h * scale));
  const paper = root.dataset.theme === "paper",
    mono = root.dataset.theme === "mono";
  const cx = w * (w < 610 ? 1.07 : 0.775),
    cy = h * 1.45,
    r = h * 1.08;
  geometry = { cx, cy, r, scale, w, h, theme, paper, mono };
  const img = ctx.createImageData(width, height),
    v = img.data;
  let seed = 827;
  const dark = paper ? [246, 244, 238] : [16, 21, 29];
  for (let j = 0, p = 0; j < height; j++) {
    for (let i = 0; i < width; i++) {
      const x = i / scale,
        y = j / scale;
      const dx = x - cx,
        dy = y - cy;
      const d = Math.sqrt(dx * dx + dy * dy) - r;
      const a = Math.atan2(dx, -dy);
      const light = Math.exp(-3.8 * (a + 0.34) ** 2);
      const edge = Math.exp(-Math.abs(d) / 2);
      const haze = d >= 0 ? Math.exp(-d / 60) : 0.14 * Math.exp(d / 45);
      const glow =
        light *
        (edge * 0.75 + haze * 0.45 + Math.exp(-Math.abs(d) / 12) * 0.67);
      const view = Math.max(
        0,
        Math.min(1, (x / w - (w < 610 ? 0.49 : 0.24)) * 3.2),
      );
      const dust =
        ((seed = (seed * 16807) % 2147483647) / 2147483647 - 0.5) *
        (d < 0 ? 8 : 15);
      const blue =
        d < 0
          ? 0
          : (0.45 + 0.5 * Math.cos(a * 3 - y / 100)) * (0.68 + 0.5 * haze);
      const copper = paper ? -1 : 1;
      const ring = Math.exp(-Math.abs(d) * 1.8) * 88;
      v[p++] =
        dark[0] +
        view * (dust + copper * (blue * 26 + ring + glow * (paper ? 58 : 232)));
      v[p++] =
        dark[1] +
        view * (dust + copper * (blue * 31 + ring + glow * (paper ? 96 : 164)));
      v[p++] =
        dark[2] +
        view *
          (dust + copper * (blue * 44 + ring + glow * (paper ? 120 : 103)));
      v[p++] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
  base = document.createElement("canvas");
  base.width = width;
  base.height = height;
  base.getContext("2d").drawImage(canvas, 0, 0);
  drawDial();
}
function drawDial() {
  if (!geometry) return;
  const { cx, cy, r, scale, w, paper, mono } = geometry;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.drawImage(base, 0, 0);
  if (mono || w < 930 || r > w * 0.27) return;
  ctx.setTransform(scale, 0, 0, scale, cx * scale, cy * scale);
  const radius = r + 32;
  const point = (i, offset = 0) => {
    const angle = (i - 6.5) * 0.103;
    return [
      (radius + offset) * Math.sin(angle),
      -(radius + offset) * Math.cos(angle),
    ];
  };
  ctx.lineWidth = 1;
  ctx.strokeStyle = paper ? "#49586680" : "#e4f4ff66";
  ctx.beginPath();
  ctx.arc(0, 0, radius, -Math.PI / 2 - 0.74, -Math.PI / 2 + 0.74);
  ctx.stroke();
  ctx.font = "12px ui-monospace, monospace";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  for (let i = 0; i < 14; i++) {
    ctx.strokeStyle = paper ? "#45515e" : "#dbe8f3ab";
    ctx.beginPath();
    ctx.moveTo(...point(i, -4));
    ctx.lineTo(...point(i, 4));
    ctx.stroke();
    ctx.fillStyle = paper ? "#263f52" : "#e5ecf4";
    ctx.fillText(String.fromCharCode(i + 65), ...point(i, 21));
  }
  if (index < 0) return;
  ctx.fillStyle = paper ? "#88320c" : "#ffcf95";
  ctx.beginPath();
  ctx.arc(...point(index), 5, 0, Math.PI * 2);
  ctx.fill();
  ctx.strokeStyle = ctx.fillStyle;
  ctx.beginPath();
  ctx.moveTo(...point(index));
  ctx.lineTo(...point(index, -32));
  ctx.stroke();
}
function positionDial() {
  const to = Object.keys(topics).indexOf(
    selected ? selected[0] : query ? "" : filter,
  );
  cancelAnimationFrame(animation);
  if (still() || to < 0 || index < 0 || to === index) {
    index = to;
    drawDial();
    return;
  }
  const start = performance.now(),
    from = index;
  function step(t) {
    const a = Math.max(0, Math.min(1, (t - start) / 280));
    index = from + (to - from) * (1 - (1 - a) ** 3);
    drawDial();
    if (a < 1) animation = requestAnimationFrame(step);
  }
  animation = requestAnimationFrame(step);
}
// Scale the previous texture during live resize. Rebuild once the viewport settles.
let resizeTimer;
new ResizeObserver(() => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(paint, 160);
}).observe(canvas);
reduced.addEventListener("change", positionDial);
