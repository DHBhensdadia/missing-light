function acquisition(ui) {
  const {
    state,
    group,
    work,
    call,
    route,
    get,
    shorten,
    field,
    file,
    read,
    save,
    block,
    more,
    facts,
    table,
    chart,
    decimal,
    need,
    refresh,
    task,
    submit,
    status,
  } = ui;
  const pane = task("intake");
  const top = block(pane, "sourcePicker");
  const intro = block(top, "");
  intro.append(
    node("h2", "Bring in a light curve"),
    node(
      "p",
      "Review the original and its clock before committing a revision.",
    ),
  );
  const entry = block(top);
  file(entry, "personal", "Observation · CSV or FITS", ".csv,.fits,.fit");
  field(entry, "productType", "Interpret as", "csv", [
    ["csv", "Personal CSV"],
    ["fits", "Mapped FITS · supply JSON"],
    ["PDCSAP_FLUX", "TESS · PDCSAP"],
    ["SAP_FLUX", "TESS · SAP"],
  ]);
  const mark = block(top, "cluster");
  const form = block(pane, "mapping");
  const preview = block(pane, "output");
  const output = block(pane, "output");
  let input = null,
    mapped = null,
    sourceFile = null,
    headings = [],
    detected = "",
    isSample = false;
  const channels = [
    "time",
    "flux",
    "cadence",
    "quality",
    "error",
    "exposure",
    "normalization",
  ];
  const suggestions = {
    time: ["time", "btjd", "jd", "mjd", "date"],
    flux: ["flux", "mag", "magnitude", "sap_flux"],
    cadence: ["cadence", "slot", "cadenceno"],
    quality: ["flag", "quality"],
    error: ["sigma", "error", "err"],
    exposure: ["exposure", "exposure_s"],
    normalization: ["normalization", "filter"],
  };
  function change() {
    mapped = null;
    preview.replaceChildren();
  }
  function close() {
    input = null;
    sourceFile = null;
    isSample = false;
    change();
    form.replaceChildren();
    $("personal").value = "";
    status("Preview closed. Original file unchanged.");
  }
  function sample() {
    let csv = "slot,btjd,mag,sigma,flag\n";
    for (let n = 0; n < 95; n++) {
      if (n >= 40 && n <= 44) continue;
      const time = n === 15 ? "" : (1 + n * 0.01).toFixed(2);
      const mag =
        n === 66
          ? ""
          : (
              10 +
              0.006 * Math.sin(n * 0.17) +
              (n >= 45 && n <= 47 ? 0.024 : 0)
            ).toFixed(5);
      csv += [n + 1, time, mag, 0.002, n === 15 ? 8 : 0].join(",") + "\n";
    }
    return btoa(csv);
  }
  function controls() {
    for (const id of ["reference_mag", "siteFields"])
      $(id).closest(id === "siteFields" ? ".siteBox" : "label").hidden =
        id === "reference_mag"
          ? get("kind") !== "magnitude"
          : !get("clock").endsWith("UTC");
    $("exposure_s").parentElement.hidden = !!get("column-exposure");
  }
  function fillMap(m) {
    for (const id of [
      "target",
      "observation",
      "product",
      "release",
      "release_notes",
      "kind",
      "unit",
      "clock",
      "stamp",
      "cadence_s",
      "reference_mag",
      "exposure_s",
    ])
      $("map-" + id)
        ? ($("map-" + id).value = m[id] ?? "")
        : ($(id).value = m[id] ?? "");
    for (const id of channels) $("column-" + id).value = m.columns?.[id] || "";
    for (const id of ["lat", "lon", "height_m", "ra", "dec"])
      $("site-" + id).value = m.site?.[id] ?? "";
    controls();
    change();
  }
  function columns(data) {
    headings = data.header;
    const seen = block(form, "block");
    seen.append(node("h3", "Original fields"));
    table(seen, "First three original rows", headings, data.preview);
    const cs = block(form);
    for (const name of channels) {
      const value =
        headings.find((h) => suggestions[name].includes(h.toLowerCase())) || "";
      field(
        cs,
        "column-" + name,
        {
          flux: "Brightness",
          time: "Time · days",
          error: "Uncertainty",
          exposure: "Exposure · s",
        }[name] || name[0].toUpperCase() + name.slice(1),
        value,
        [
          ["", ["time", "flux"].includes(name) ? "Choose column" : "Unused"],
          ...headings,
        ],
      );
    }
    const info = block(form);
    for (const [key, title] of [
      ["target", "Target"],
      ["observation", "Observation"],
      ["product", "Product"],
      ["release", "Release"],
      ["release_notes", "Release notes"],
    ])
      field(info, "map-" + key, title);
    const phot = block(form);
    field(phot, "kind", "Measurement", "flux", [
      ["flux", "Linear flux"],
      ["magnitude", "Magnitude"],
    ]);
    field(phot, "unit", "Input unit");
    field(phot, "reference_mag", "Reference magnitude", "", "number");
    field(phot, "cadence_s", "Nominal cadence · s", "", "number");
    field(phot, "exposure_s", "Exposure · s", "", "number");
    field(phot, "clock", "Time system", "unknown", [
      "unknown",
      "BTJD_TDB",
      "BJD_TDB",
      "JD_UTC",
      "MJD_UTC",
    ]);
    field(phot, "stamp", "Timestamp marks", "", [
      ["", "Choose position"],
      "start",
      "middle",
      "end",
    ]);
    const site = block(form, "siteBox");
    site.append(
      node(
        "p",
        "For UTC, declare the observatory and target position. With missing site information the audit may withhold a projection.",
      ),
    );
    const inputs = block(site);
    inputs.id = "siteFields";
    for (const [key, name] of [
      ["lon", "East longitude · °"],
      ["lat", "Latitude · °"],
      ["height_m", "Height · m"],
      ["ra", "ICRS RA · °"],
      ["dec", "ICRS Dec · °"],
    ])
      field(inputs, "site-" + key, name, "", "number");
    $("kind").onchange = () => {
      $("unit").value = get("kind") === "magnitude" ? "mag" : "";
      controls();
    };
    $("clock").onchange = $("column-exposure").onchange = controls;
    controls();
  }
  function mapping() {
    if (detected === "fits") return JSON.parse(get("fitsMap"));
    if (detected !== "csv") return null;
    const m = { columns: {} };
    for (const id of channels) {
      const v = get("column-" + id);
      if (v) m.columns[id] = v;
    }
    for (const id of [
      "target",
      "observation",
      "product",
      "release",
      "release_notes",
    ])
      m[id] = get("map-" + id);
    for (const id of ["clock", "stamp", "unit", "kind"]) m[id] = get(id);
    if (m.kind === "magnitude") m.reference_mag = decimal("reference_mag");
    m.cadence_s = decimal("cadence_s");
    if (!m.columns.exposure) m.exposure_s = decimal("exposure_s");
    if (m.clock.endsWith("UTC")) {
      const keys = ["lon", "lat", "height_m", "ra", "dec"];
      if (keys.some((k) => get("site-" + k)))
        m.site = Object.fromEntries(keys.map((k) => [k, decimal("site-" + k)]));
    }
    return m;
  }
  function params() {
    const exclude = get("excludeRows")
      .trim()
      .split("\n")
      .filter(Boolean)
      .map((line) => {
        const match = line.match(/^(\d+)=(.+)$/);
        if (!match) throw Error("Use one row=reason per line.");
        return [Number(match[1]), match[2]];
      });
    return {
      mapping: mapping(),
      file: input,
      flux: detected,
      sort: $("orderSamples").checked,
      exclude,
    };
  }
  async function begin(demo) {
    const mode = demo ? "csv" : get("productType");
    const selected = demo ? null : $("personal").files[0];
    const bytes = demo ? sample() : await read(selected);
    const data = mode === "csv" ? await call("columns", { file: bytes }) : null;
    detected = mode;
    input = bytes;
    sourceFile = selected;
    isSample = demo;
    form.replaceChildren();
    change();
    form.append(
      node(
        "p",
        demo
          ? "Simulation · 90 recorded rows, five missing slots, a flag and a dip at the gap edge."
          : selected.name +
              " · Confirm all suggested channels and clock settings.",
      ),
    );
    if (mode === "csv") {
      const mappingFile = file(
        form,
        "mapFile",
        "Optional saved mapping · JSON",
        ".json",
      );
      mappingFile.onchange = () =>
        work(async () => {
          fillMap(JSON.parse(await mappingFile.files[0].text()));
        });
      columns(data);
      if (demo)
        fillMap({
          target: "Simulated variable",
          observation: "Night A",
          product: "Simulation",
          release: "1",
          release_notes: "Synthetic gap-edge exercise",
          columns: {
            time: "btjd",
            flux: "mag",
            error: "sigma",
            cadence: "slot",
            quality: "flag",
          },
          kind: "magnitude",
          unit: "mag",
          reference_mag: 10,
          clock: "BTJD_TDB",
          stamp: "middle",
          cadence_s: 864,
          exposure_s: 120,
        });
    }
    if (mode === "fits")
      field(
        form,
        "fitsMap",
        "Personal FITS mapping with extension · JSON",
        "",
        "textarea",
      );
    const extra = more(form, "Ordering and exclusions");
    field(
      extra,
      "orderSamples",
      "Sort projection by cadence or time",
      "",
      "checkbox",
    );
    field(
      extra,
      "excludeRows",
      "Original row exclusions · one row=reason per line",
      "",
      "textarea",
    );
    form.append(
      group(
        submit("Preview audit", inspect, "auditPreview", true),
        button("Cancel", close),
      ),
    );
    return demo
      ? "Simulated data loaded. Review the mapping."
      : "No revision saved yet.";
  }
  function invalidate() {
    change();
    form.replaceChildren();
    input = null;
  }
  $("personal").onchange = $("productType").onchange = invalidate;
  form.oninput = change;
  mark.append(
    submit("Read fields", () => begin(false), "readFields", true),
    submit("Try a simulated night", () => begin(true), "nightSample"),
  );
  async function inspect() {
    const data = await call("import", params());
    mapped = data.id;
    display(preview, data, true);
    preview.scrollIntoView({ block: "start" });
    return "Preview only · no source saved.";
  }
  async function commit() {
    if (!mapped) throw Error("Preview the current settings first.");
    if (!isSample) input = await read(sourceFile);
    const data = await call("import", {
      ...params(),
      save: true,
      preview: mapped,
    });
    state.parent = data.id;
    close();
    await refresh();
    display(output, data, false);
    output.scrollIntoView({ block: "start" });
    return data.saved
      ? "Revision preserved."
      : "Identical revision already stored. No duplicate created.";
  }
  function display(el, data, temporary) {
    const a = data.report,
      c = a.coverage,
      m = a.mapping;
    el.replaceChildren();
    const title = block(el, "row");
    title.append(
      node("h2", m.target + " · " + m.observation),
      node("span", temporary ? "Preview" : shorten(data.id), "eyebrow"),
    );
    el.append(
      node(
        "p",
        a.blockers.length
          ? "Audit only · " + a.blockers.join(" · ")
          : "Prepared · " +
              a.clock.output +
              " relative to JD " +
              a.clock.reference_jd,
      ),
    );
    const svg = chart(
      el,
      "Time ordered cadence coverage, with gaps unfilled",
      780,
      104,
    );
    const span = Math.max(1, c.slots);
    const x = (n) => 20 + ((n - c.first) / span) * 740;
    // Draw every interval. At high density use runs, never a truncated prefix.
    function band(first, last, rejected) {
      if (first > last) return;
      const h = rejected ? 12 : 44;
      const tick = (start, length) =>
        svg("rect", {
          x: x(start),
          y: 59 - h,
          width: Math.max(0.6, (740 / span) * length),
          height: h,
          class: rejected ? "rejected" : "recorded",
        });
      if (span <= 220)
        for (let i = 0; i <= last - first; i++) tick(first + i, 0.72);
      else tick(first, last - first + 1);
    }
    let cursor = c.first;
    for (const gap of c.timeline) {
      band(cursor, gap.first - 1, false);
      if (!gap.reasons.includes("absent cadence"))
        band(gap.first, gap.last, true);
      cursor = gap.last + 1;
    }
    band(cursor, c.last, false);
    svg("text", { x: 20, y: 87 }, "First   " + c.first);
    svg("text", { x: 760, y: 87, "text-anchor": "end" }, "Last   " + c.last);
    el.append(
      node(
        "p",
        c.usable +
          " usable / " +
          c.slots +
          " slots · " +
          c.lost +
          " lost · " +
          (c.duty * 100).toFixed(1) +
          "% duty",
      ),
    );
    if (c.timeline.length) {
      const gaps = more(el, "Lost intervals · " + c.timeline.length);
      gaps.append(
        node(
          "p",
          "Short marks show rejected slots. Blank spans are absent cadences. Check exact bounds here for gaps smaller than a pixel.",
        ),
      );
      table(
        gaps,
        "Lost intervals",
        ["First", "Last", "Reasons"],
        c.timeline
          .slice(0, 200)
          .map((g) => [g.first, g.last, g.reasons.join(" · ")]),
      );
      if (c.timeline.length > 200)
        gaps.append(
          node(
            "p",
            "First 200 intervals. Save the audit for the complete list.",
          ),
        );
    }
    if (a.notices.length) el.append(node("p", a.notices.join(" · ")));
    const actions = block(el, "cluster");
    if (temporary)
      actions.append(
        submit(
          a.blockers.length ? "Preserve audit" : "Save revision",
          commit,
          "saveRevision",
          true,
        ),
        button("Cancel preview", close),
      );
    else {
      actions.append(
        button("Compare reductions", () => route("baseline")),
        button("Evidence history", () => route("history")),
      );
      for (const key of ["original", "table"]) {
        if (key === "table" && a.blockers.length) continue;
        actions.append(
          submit(
            "Download " + key,
            async () => {
              const r = await call(key, { parent: data.id });
              save(r.name, r.file, true);
              return "Download requested.";
            },
            "get-" + key,
          ),
        );
      }
    }
    actions.append(button("Save audit JSON", () => save("audit.json", a)));
    const rows = more(el, "Native and interpreted rows · " + a.rows.length);
    const panel = block(rows, "");
    let offset = 0;
    function show() {
      panel.replaceChildren();
      const prev = button("Previous", () => {
          offset -= 100;
          show();
        }),
        next = button("Next", () => {
          offset += 100;
          show();
        });
      prev.disabled = !offset;
      next.disabled = offset + 100 >= a.rows.length;
      panel.append(
        group(
          prev,
          node(
            "span",
            "Rows " +
              (offset + 1) +
              "–" +
              Math.min(offset + 100, a.rows.length),
          ),
          next,
        ),
      );
      table(
        panel,
        "Original and interpreted measurements",
        [
          "Row",
          "Slot",
          "Native day",
          "BTJD",
          "Original",
          "Flux",
          "Error",
          "Quality",
          "Support",
        ],
        a.rows
          .slice(offset, offset + 100)
          .map((r) => [
            r.row,
            r.cadence,
            r.native.time,
            r.time,
            r.native.flux,
            r.flux,
            r.error,
            r.quality,
            [...r.causes, ...r.issues].join(" · ") || "Usable",
          ]),
      );
    }
    show();
    const detail = more(el, "Provenance and clock");
    facts(detail, [
      ["Source SHA-256", a.source_sha256],
      ["Clock", a.clock.input + " · " + a.clock.stamp],
      ["Product", m.product + " · " + m.release],
      ["Flux", m.columns.flux + " · " + m.unit],
      ["Correction", a.clock.correction],
      ["Reasons may overlap", JSON.stringify(c.reasons)],
    ]);
  }
  pane.append(
    submit(
      "Inspect saved revision",
      async () => {
        const data = await call("source", { parent: need() });
        display(output, data, false);
      },
      "reopenAudit",
    ),
  );
  state.republish.set("intake", () => {
    output.replaceChildren();
    $("reopenAudit").hidden = !state.parent;
  });
  identityAndInventory(ui);
}

function identityAndInventory(ui) {
  const {
    task,
    file,
    field,
    decimal,
    call,
    get,
    read,
    files,
    group,
    submit,
    block,
    table,
    chart,
    facts,
    save,
    more,
  } = ui;
  const target = task("target");
  target.append(
    node(
      "p",
      "Resolve aliases or coordinates against a dated local catalogue. A positional match cannot identify which star dimmed.",
    ),
  );
  const q = block(target);
  file(q, "catalogueFile", "Star catalogue · JSON", ".json");
  field(q, "aliasName", "Name or alias");
  field(q, "raQuery", "Or RA · degrees", "", "number");
  field(q, "decQuery", "Declination · degrees", "", "number");
  field(q, "epochQuery", "Observation · Julian year", "", "number");
  field(q, "radiusQuery", "Radius · arcsec", "2", "number");
  const reply = node("div", null, "output");
  q.oninput = () => reply.replaceChildren();
  target.append(
    submit(
      "Compare positions",
      async () => {
        reply.replaceChildren();
        const alias = get("aliasName").trim();
        if (alias && (get("raQuery") || get("decQuery")))
          throw Error("Choose an alias or coordinates, not both.");
        const d = await call("match", {
          file: await read($("catalogueFile").files[0]),
          epoch: decimal("epochQuery"),
          radius: decimal("radiusQuery"),
          ...(alias
            ? { name: alias }
            : { coords: [decimal("raQuery"), decimal("decQuery")] }),
        });
        reply.append(
          node("h2", d.review ? "Identity unresolved" : d.identity),
          node("p", d.reason || d.source + " · " + d.captured),
        );
        if (d.unresolved) {
          table(
            reply,
            "Unresolved catalogue",
            ["Identifier", "Epoch", "Aliases"],
            d.unresolved.map((r) => [r.id, r.epoch, r.aliases?.join(", ")]),
          );
          return;
        }
        if (!d.matches.length) {
          reply.append(
            node("p", "No matching position. Review the epoch and radius."),
          );
          return;
        }
        const svg = chart(
          reply,
          "ICRS coordinates relative to first match, east left, north up",
          740,
          254,
        );
        const [a, b] = d.matches[0].position;
        const project = ([x, y]) => [
          (((x - a + 540) % 360) - 180) * Math.cos((b * Math.PI) / 180) * 3600,
          (y - b) * 3600,
        ];
        const pts = d.matches
          .slice(0, 40)
          .map((r) => [
            project([r.native.ra, r.native.dec]),
            project(r.position),
          ]);
        const extent = Math.max(
          0.01,
          d.radius_arcsec,
          ...pts.flat(2).map(Math.abs),
        );
        if (extent < 3600 && Math.abs(b) < 85) {
          const scale = 96 / extent;
          for (const radius of [32, 64, 96])
            svg("circle", { cx: 370, cy: 125, r: radius, class: "reticle" });
          svg("path", { d: "M140 125H600 M370 10V240", class: "reticle" });
          const labels = [];
          pts.forEach(([[x, y], [u, v]], i) => {
            const X = 370 - u * scale,
              Y = 125 - v * scale;
            svg("line", {
              x1: 370 - x * scale,
              x2: X,
              y1: 125 - y * scale,
              y2: Y,
              class: "drift",
            });
            svg("circle", { cx: X, cy: Y, r: 5, class: "recorded" });
            // Keep adjacent or coincident aliases legible without moving their positions.
            const sign = i % 2 ? -1 : 1;
            const tx = X + sign * 29;
            const ty = Array.from({ length: 12 }, (_, j) => 16 + j * 20)
              .sort((a, b) => Math.abs(a - Y) - Math.abs(b - Y))
              .find((t) =>
                labels.every(
                  ([x, y]) => Math.abs(x - tx) > 24 || Math.abs(y - t) > 18,
                ),
              );
            if (ty !== undefined) {
              labels.push([tx, ty]);
              svg("line", {
                x1: X,
                y1: Y,
                x2: tx - sign * 11,
                y2: ty,
                class: "leader",
              });
              svg(
                "text",
                { x: tx, y: ty + 5, "text-anchor": "middle" },
                String(i + 1),
              );
            }
          });
          svg("text", { x: 20, y: 28 }, "N ↑   E ←");
          svg(
            "text",
            { x: 20, y: 234 },
            "Outer radius  " + extent.toFixed(3) + "″",
          );
        } else
          for (const n of reply.querySelectorAll(".chartWindow,.plotSize"))
            n.remove();
        reply.append(
          node(
            "p",
            "Offsets use the first match as origin. Table separations use the search centre. Up to 40 positions shown. Crowded labels may be omitted.",
          ),
        );
        table(
          reply,
          "Catalogue candidates",
          [
            "Mark",
            "ID",
            "Native year",
            "RA · " + d.epoch,
            "Dec",
            "Offset ″",
            "Motion",
          ],
          d.matches.map((r, i) => [
            i + 1,
            r.id,
            r.native.epoch,
            ...r.position.map((v) => v.toFixed(7)),
            r.separation_arcsec.toFixed(4),
            r.motion_missing ? "Unknown" : r.shift_arcsec.toFixed(3) + "″",
          ]),
        );
        reply.append(
          button("Download match record", () => save("match.json", d)),
        );
      },
      "comparePositions",
      true,
    ),
    reply,
  );
  const archive = task("inventory");
  archive.append(
    node(
      "p",
      "Check a local TESS selection against the archive index. Processing codes, file counts and unique targets are separate.",
    ),
  );
  const f = block(archive);
  file(f, "requestList", "Requested targets · CSV", ".csv");
  file(f, "archiveIndex", "Archive list · filenames", ".txt,.sh");
  field(f, "sectorId", "Sector", "", "number");
  field(f, "cadenceSeconds", "Cadence · s", "120", ["20", "120"]);
  field(f, "processing", "Processing code · four digits");
  const extras = block(more(archive, "Eligible parent and local releases"));
  file(extras, "eligibleFile", "Eligible parent · CSV", ".csv");
  file(extras, "otherFile", "Other cadence · CSV", ".csv");
  file(extras, "tessProducts", "Local TESS products · FITS", ".fits", true);
  field(extras, "releaseId", "Expected data release", "", "number");
  const inventory = node("div", null, "output");
  f.oninput = extras.oninput = () => inventory.replaceChildren();
  archive.append(
    submit(
      "Check inventory",
      async () => {
        inventory.replaceChildren();
        const d = await call("inventory", {
          targets: await read($("requestList").files[0]),
          index: await read($("archiveIndex").files[0]),
          sector: decimal("sectorId"),
          cadence: decimal("cadenceSeconds"),
          processing: get("processing"),
          parent: (await files("eligibleFile"))[0],
          other: (await files("otherFile"))[0],
          products: await files("tessProducts"),
          release: get("releaseId") ? decimal("releaseId") : null,
        });
        const a = d.archive;
        const counts = [
          ["Requested targets", d.expected],
          ["In selected processing", d.expected - d.absent_from_index.length],
          ["Unique files · all processing", a.unique_files],
        ];
        const svg = chart(
          inventory,
          "Requested stars, listed stars and distinct files",
          740,
          165,
        );
        counts.forEach(([label, v], i) => {
          const y = 15 + i * 52;
          svg("text", { x: 0, y: y + 17 }, label);
          svg("rect", {
            x: 300,
            y,
            width: (355 * v) / Math.max(1, d.expected, a.unique_files),
            height: 20,
            class: i === 2 ? "rejected" : "recorded",
          });
          svg("text", { x: 730, y: y + 17, "text-anchor": "end" }, String(v));
        });
        facts(inventory, [
          ...counts,
          ["Missing TICs", d.absent_from_index.join(", ") || "None"],
          ["Multiple reductions", a.reprocessed.join(", ") || "None"],
          [
            "Eligible comparison",
            d.selection
              ? d.selection.selected_in_parent + " of " + d.selection.size
              : "Withheld · no parent list",
          ],
          [
            "Missing release",
            d.local
              ? d.local.missing.join(", ") || "None"
              : "No local release supplied",
          ],
        ]);
        table(
          inventory,
          "Processing groups",
          ["Processing", "Targets"],
          Object.entries(a.targets_by_processing),
        );
        if (d.local)
          table(
            inventory,
            "File receipts",
            ["TIC", "Release", "Pipeline", "Use"],
            d.local.files.map((r) => [
              r.identity.TICID,
              r.identity.DATA_REL,
              r.identity.PROCVER,
              r.reasons.join(", ") || "Eligible",
            ]),
          );
        inventory.append(
          button("Save inventory JSON", () => save("inventory.json", d)),
        );
      },
      "checkInventory",
      true,
    ),
    inventory,
  );
}

function productReaders(ui) {
  const {
    task,
    field,
    file,
    more,
    block,
    group,
    table,
    call,
    read,
    submit,
    get,
    facts,
    save,
    decimal,
  } = ui;
  for (const [pageKey, action, title, ext] of [
    ["target", "profile", "Stellar profile", ".json"],
    [
      "inventory",
      "validation",
      "Pipeline validation · revealed evidence",
      ".xml",
    ],
    ["intake", "integrity", "Check FITS integrity", ".fits,.fit"],
    ["baseline", "flux", "Compare TESS flux products", ".fits"],
  ]) {
    const detail = more(task(pageKey), title);
    if (action === "validation")
      detail.append(
        node(
          "p",
          "Keep this closed during blind review. Reveal only after independent decisions. Only the selected XML is inspected.",
        ),
      );
    const input = file(detail, action + "File", title + " · " + ext, ext);
    const form = block(detail);
    if (["profile", "validation"].includes(action))
      field(form, action + "Tic", "TIC", "", "number");
    if (action === "profile") field(form, "solutionName", "Solution ID");
    if (action === "validation") {
      field(form, "ordinal", "Signal number", "1", "number");
      field(
        detail,
        "unblind",
        "Reveal validation results for this signal",
        "",
        "checkbox",
      );
    }
    if (action === "flux") {
      for (const [id, label, value] of [
        ["epoch", "Epoch · BTJD", ""],
        ["period", "Period · d", ""],
        ["duration", "Duration · h", ""],
        ["minimum", "Minimum per band", "3"],
        ["threshold", "Loss threshold · ppm", ""],
      ])
        field(form, "flux-" + id, label, value);
    }
    const output = node("div", null, "output");
    detail.oninput = () => output.replaceChildren();
    detail.append(
      submit(
        action === "validation" ? "Read revealed XML" : title,
        async () => {
          output.replaceChildren();
          const f = input.files[0];
          const request = {};
          if (action === "validation") {
            if (!$("unblind").checked)
              throw Error(
                "Withheld. Explicitly reveal this evidence before reading.",
              );
            Object.assign(request, {
              name: f?.name,
              tce: decimal("ordinal"),
              reveal: true,
            });
          }
          if (["profile", "validation"].includes(action))
            request.tic = decimal(action + "Tic");
          if (action === "profile") request.solution = get("solutionName");
          if (action === "flux")
            Object.assign(request, {
              epoch: get("flux-epoch"),
              period: get("flux-period"),
              duration: get("flux-duration"),
              minimum: decimal("flux-minimum"),
              threshold: decimal("flux-threshold"),
            });
          const d = await call(action, { ...request, file: await read(f) });
          if (action === "profile") {
            const model = d.solutions[d.selected];
            output.append(node("p", model.reference));
            table(
              output,
              "Reported intervals",
              ["Parameter", "Unit", "Lower", "Value", "Upper"],
              Object.entries(model.reported).map(([key, r]) => [
                key,
                d.units[key],
                ...[r?.low, r?.value, r?.high].map((v) =>
                  v == null ? null : Number(v.toPrecision(9)),
                ),
              ]),
            );
            for (const [name, values] of Object.entries(d.comparisons)) {
              const cmp = more(output, "Compare " + name);
              table(
                cmp,
                "Other solution minus selected",
                ["Parameter", "Difference", "Disjoint"],
                Object.entries(values).map(([k, r]) => [
                  k,
                  r.other_minus_selected,
                  r.disjoint,
                ]),
              );
            }
          } else if (action === "validation") {
            facts(output, [
              ["Pipeline status", d.status],
              ["TIC", d.tic],
              ["Signal", d.tce],
              ["Sector range", d.first_sector + "–" + d.last_sector],
              ...Object.entries(d.search || {}),
            ]);
          } else if (action === "integrity") {
            table(
              output,
              "HDU integrity",
              ["Extension", "Status", "Raw", "Astropy"],
              d.checks.map((h) => [h.hdu, h.status, h.whole, h.astropy_whole]),
            );
          } else {
            output.append(
              node(
                "p",
                (d.simulated ? "Simulated · " : "") +
                  d.events.length +
                  " event windows · " +
                  d.threshold +
                  " ppm threshold",
              ),
            );
            table(
              output,
              "Paired reductions",
              ["Window", "Threshold crossing", "Difference · ppm"],
              d.events.map((e, i) => [i + 1, e.state, e.delta_ppm]),
            );
            output.append(
              button("Inspect paired flux", () =>
                openReport(
                  "flux",
                  "TESS · paired flux",
                  JSON.stringify(d).replaceAll("<", "\\u003c"),
                  null,
                ),
              ),
            );
          }
          output.append(
            group(button("Save record", () => save(action + ".json", d))),
          );
        },
        "run-" + action,
      ),
      output,
    );
  }
}
