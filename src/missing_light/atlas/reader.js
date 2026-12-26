// Installed in an isolated report. Only control names and availability cross the boundary.
(() => {
  const send = (event, fields = {}) =>
    parent.postMessage({ event, ...fields }, "*");
  let failed = false;
  const error = () => {
    failed = true;
    send("error");
  };
  addEventListener("error", error);
  addEventListener("unhandledrejection", error);
  addEventListener("load", () => {
    // Standalone bookmark URLs cannot point into a transient embedded document.
    const save = document.getElementById("save");
    if (save && save.textContent === "Bookmark") {
      save.textContent = "Bookmark info";
      save.onclick = () => send("bookmark");
    }
    if (!failed) send("ready");
  });
  let last = null;
  document.addEventListener("focusin", (e) => {
    last = e.target;
  });
  addEventListener("message", (e) => {
    if (e.source !== parent || !e.data || e.data.event !== "locate") return;
    const id = e.data.anchor;
    const modal = document.querySelector("dialog[open]");
    const visible = (n) =>
      n &&
      n.getClientRects().length &&
      !n.disabled &&
      (!modal || modal.contains(n));
    const target = id ? document.getElementById(id) : last;
    if (id && target && (!modal || modal.contains(target))) {
      // Closed disclosures can report a layout box but still reject focus.
      for (let p = target.parentElement; p; p = p.parentElement) {
        if (p instanceof HTMLDetailsElement) p.open = true;
      }
    }
    if (!visible(target)) {
      if (id) send("unavailable");
      if (visible(last)) last.focus({ preventScroll: true });
      return;
    }
    if (!id) {
      target.focus({ preventScroll: true });
      return;
    }
    if (target.tabIndex < 0) target.tabIndex = -1;
    target.focus({ preventScroll: true });
    if (document.activeElement !== target) {
      send("unavailable");
      return;
    }
    target.scrollIntoView({ block: "center", behavior: "instant" });
    if (
      !matchMedia("(prefers-reduced-motion: reduce)").matches &&
      !e.data.still
    ) {
      target.animate(
        [
          { outline: "3px solid var(--focus)" },
          { outline: "3px solid transparent" },
        ],
        { duration: 950 },
      );
    }
  });
})();
