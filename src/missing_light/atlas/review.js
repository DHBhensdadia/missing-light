// Coordinator studies have their own index. Reviewers receive stand-alone files.
function reviewDesk(ui) {
  const {
    task,
    field,
    file,
    files,
    option,
    pages,
    state,
    block,
    group,
    submit,
    refresh,
    shorten,
    save,
    call,
    route,
  } = ui;
  const forms = {},
    selected = {},
    current = {};
  const request = async (op, data = {}) => call("review", { op, ...data });
  const kind = (k) => (k === "review" ? "queue" : k);
  const known = (id) => state.review.find((r) => r.id === id);
  const choices = () => {
    for (const [key, form] of Object.entries(forms)) {
      const old = form.pick.value;
      const rows = state.review.filter((v) => v.page === kind(key));
      form.saved.hidden = !rows.length;
      form.pick.replaceChildren();
      for (const r of rows)
        option(
          form.pick,
          r.id,
          [
            r.example || r.origin === "simulation" ? "Simulation" : "Study",
            r.study || "",
            r.orbit ? "Orbits" : r.watch ? "Arrivals" : "",
            shorten(r.id),
            r.stamp,
          ]
            .filter(Boolean)
            .join(" · "),
        );
      if (known(old)) form.pick.value = old;
    }
  };
  state.republish.set("studies", choices);
  function page(k, controls, render) {
    const host = task(k);
    host.classList.add("signalPage", "validation", "diagnostic", "inquiry");
    host.append(node("p", pages[k].question, "studyQuestion"));
    const saved = block(host, "savedStudy");
    const pick = field(saved, k + "-studies", "Saved studies", "", []);
    saved.append(
      submit(
        "Open saved",
        () => perform(k, "load", {}, pick.value),
        k + "-open",
      ),
    );
    controls(host);
    const out = block(host, "signalOutput");
    out.tabIndex = -1;
    forms[k] = { saved, pick, out, render };
  }
  function display(k, item) {
    const { meta, result } = item,
      { out, render, pick } = forms[k];
    current[k] = item;
    pick.value = meta.id;
    out.replaceChildren(
      node(
        "p",
        (meta.example || meta.origin === "simulation"
          ? "Simulation"
          : "Private study") +
          "  /  " +
          shorten(meta.id) +
          "  ·  " +
          meta.stamp,
        "condition",
      ),
    );
    render(out, result, meta);
  }
  state.syncCase = (k) => {
    if (kind(k) !== "queue" || !current[k]) return;
    const item = current[k],
      rid = selected[item.meta.id];
    const index = item.result.report.allocation.order.indexOf(rid),
      pick = $(k + "Select");
    if (pick && index >= 0 && index !== +pick.value) {
      pick.value = String(index);
      pick.onchange();
    }
  };
  async function perform(
    k,
    op,
    data = {},
    id = current[k]?.meta.id,
    onSuccess,
  ) {
    if (op !== "start" && !id) throw Error("Select a study first.");
    const result = await request(op, {
      ...data,
      ...(op === "start" ? { page: kind(k) } : { id }),
    });
    onSuccess?.();
    if (op === "start") await refresh();
    if (kind(k) === "queue") {
      const other = k === "review" ? "queue" : "review";
      display(other, result);
    }
    display(k, result);
    const out = forms[k].out;
    out.focus({ preventScroll: true });
    out.scrollIntoView({ block: "start" });
    return "Opened " + shorten(result.meta.id);
  }
  function start(k, params = { example: true }) {
    return perform(k, "start", params);
  }
  async function download(op, params, meta) {
    const item = await request(op, {
      ...params,
      ...(meta ? { id: meta.id } : {}),
    });
    const data = meta ? item.result : item;
    save(data.name, data.file, true);
    return (
      "Download requested · " + data.name + ". Check the copy before sharing."
    );
  }
  const detailed = (host, view, payload, title = "Inspect full report") => {
    host.append(
      button(title, () => {
        cancelOpening();
        openReport(
          view,
          host.closest("section")?.querySelector(".condition")?.textContent ||
            "Private study",
          JSON.stringify(payload).replaceAll("<", "\\u003c"),
          null,
        );
      }),
    );
  };
  async function collect(input) {
    const content = await files(input.id);
    return [...input.files].map((f, i) => ({ name: f.name, file: content[i] }));
  }
  const upload = (p, id, label, many = false) =>
    file(p, id, label, ".json", many);
  const menu = (items, title) => items.map((x, i) => [String(i), title(x, i)]);
  const small = (p, v, style = "keyline") => p.append(node("p", v, style));
  const control = (p, k, title) =>
    p.append(button(title || pages[k].title + " →", () => route(k)));
  const tools = {
    ...ui,
    ...signalPlots(ui),
    page,
    control,
    selected,
    download,
    request,
    perform,
    collect,
    start,
    detailed,
    upload,
    small,
    menu,
  };
  learningDesk(tools);
  campaignDesk(tools);
  handoffDesk(tools);
  observingDesk(tools);
}
