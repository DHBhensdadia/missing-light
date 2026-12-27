function operations(ui) {
  const {
    state,
    task,
    group,
    call,
    field,
    file,
    files,
    get,
    submit,
    block,
    table,
    chart,
    facts,
    more,
    shorten,
    save,
    sourceLabel,
    refresh,
    option,
    route,
    status,
    decimal,
  } = ui;
  const prep = task("estimate"),
    jobs = task("jobs"),
    transfer = task("transfer");
  const selectors = [];
  function jobPicker(area) {
    const pick = field(
      area,
      "request-" + selectors.length,
      "Request · stored locally",
      "",
      [],
    );
    pick.onchange = () => {
      state.job = pick.value;
      redraw();
      status("");
    };
    selectors.push(pick);
  }
  function requireJob() {
    if (!state.job) throw Error("Prepare or receive a request first.");
    return state.job;
  }
  function redraw() {
    for (const pick of selectors) {
      pick.replaceChildren();
      option(pick, "", "Select request");
      for (const job of state.data.jobs)
        option(
          pick,
          job.id,
          shorten(job.id) +
            " · " +
            new Date(job.modified * 1000).toLocaleString(),
        );
      pick.value = state.job;
    }
    result.replaceChildren();
    estimate.replaceChildren();
    returns.replaceChildren();
  }
  prep.append(
    node(
      "p",
      "Group observations by target. Each needs two distinct, non-overlapping seasons with compatible clocks, units and fields.",
    ),
  );
  const choose = more(prep, "Select saved observations");
  choose.open = true;
  const available = block(choose, "checks");
  file(prep, "preparedFiles", "Or add prepared tables · JSON", ".json", true);
  const params = block(prep);
  field(params, "referenceJD", "Reference · JD", "2457000");
  field(params, "epochs", "Epochs · day offsets", "0.5");
  field(params, "periodGrid", "Periods · days", "0.997, 1, 1.003");
  field(params, "spanHours", "Duration · h", "1.44");
  field(params, "minimumCount", "Minimum per band", "3", "number");
  const values = (id) =>
    get(id)
      .split(",")
      .map((v) => v.trim());
  function simulation() {
    const tables = [];
    for (const dip of [true, false])
      for (const start of [0, 10]) {
        const samples = Array.from({ length: 300 }, (_, i) => ({
          row: i,
          cadence: i,
          time: (start + i / 100).toFixed(2),
          flux: dip && Math.abs((i % 100) - 50) < 3 ? 990 : 1000,
          quality: 0,
        }));
        tables.push(
          btoa(
            JSON.stringify({
              ...book.example.meta,
              release_notes: "Synthetic seasonal exercise",
              target: dip ? "Simulated dip" : "Simulated control",
              observation: "Season " + start,
              samples,
            }),
          ),
        );
      }
    return tables;
  }
  const checked = () =>
    [...available.querySelectorAll(":checked")].map((v) => v.value);
  async function create(demo) {
    const data = await call("prepare", {
      sources: demo ? [] : checked(),
      files: demo ? simulation() : await files("preparedFiles"),
      grid: {
        reference: get("referenceJD"),
        epochs: values("epochs"),
        periods: values("periodGrid"),
        duration_hours: get("spanHours"),
        minimum: decimal("minimumCount"),
      },
    });
    state.job = data.request;
    await refresh();
    return (
      "Request " +
      shorten(state.job) +
      " saved. Run a pilot before committing time."
    );
  }
  prep.append(
    group(
      submit("Prepare request", () => create(false), "prepareJob", true),
      submit(
        "Prepare two simulated targets",
        () => create(true),
        "simulateJob",
      ),
    ),
  );
  jobPicker(prep);
  const estimate = node("div", null, "output");
  prep.append(
    group(
      submit(
        "Time a pilot",
        async () => {
          const p = await call("pilot", { request: requireJob() });
          estimate.replaceChildren();
          estimate.append(
            node("h2", p.evaluations.toLocaleString() + " sample evaluations"),
          );
          facts(estimate, [
            ["Request", p.request],
            ["Usable samples", p.usable + " / " + p.cadences],
            ["Trials", p.trials],
            ["Request bytes", p.request_bytes],
            ["Projected result bytes", p.projected_bytes],
            ["Local projection", p.projected_s.toPrecision(3) + " s"],
            ["Remote capacity", "Unknown"],
          ]);
          table(
            estimate,
            "Pilot timings",
            ["Target", "Trials", "Read · s", "One trial · s"],
            p.items.map((i) => [
              i.target,
              i.trials,
              i.preparation_s.toPrecision(3),
              i.sample_s.toPrecision(3),
            ]),
          );
          estimate.append(
            node(
              "p",
              "One trial per target on this host. Projections exclude export, disk growth, scheduling and other work. Remote RAM, disk and finish time are unknown.",
            ),
          );
        },
        "timePilot",
      ),
      button("Jobs and recovery →", () => route("jobs")),
    ),
    estimate,
  );
  jobs.append(
    node(
      "p",
      "Verify stored results or continue one target at a time. Pause takes effect after the current target. Reloading never starts another run.",
    ),
  );
  jobPicker(jobs);
  const result = node("div", null, "output");
  function show(report) {
    result.replaceChildren();
    result.append(
      node("h2", report.verified + " of " + report.targets + " verified"),
    );
    const strip = chart(
      result,
      "Progress by target · " +
        report.verified +
        " verified of " +
        report.targets,
      740,
      55,
    );
    const width = 738 / report.targets;
    report.items.forEach((item, i) =>
      strip("rect", {
        x: i * width,
        y: 8,
        width: width * 0.98,
        height: item.state === "verified" ? 37 : 18,
        class:
          item.state === "failed"
            ? "rejected"
            : item.state === "verified"
              ? "recorded"
              : "waiting",
      }),
    );
    facts(result, [
      ["Request", report.request],
      ["Remaining evaluations", report.remaining_evaluations],
      ["Needs review", report.failed],
    ]);
    const detail = node("div");
    table(
      result,
      "Verified work",
      ["Target", "Status", "Outcome", "Seconds"],
      report.items.map((row) => [
        submit(
          row.target,
          async () => {
            const r = await call("status", {
              request: requireJob(),
              target: row.target,
            });
            if (!r.detail) throw Error("No verified result for this target.");
            detail.replaceChildren(
              node("p", "Verified record · " + row.key),
              button("Save target result", () => save("target.json", r.detail)),
            );
          },
          "result-" + row.key,
        ),
        row.state,
        row.reason || row.outcome,
        row.elapsed_s?.toFixed(4),
      ]),
    );
    result.append(detail);
  }
  const pause = button("Pause after target", () => {
    state.stop = true;
    status("Pausing after the current target…");
  });
  pause.id = "pauseJob";
  pause.hidden = true;
  async function run(all) {
    state.stop = false;
    pause.hidden = !all;
    try {
      const request = requireJob();
      let r = await call("status", { request });
      show(r);
      while (!state.stop && r.verified < r.targets) {
        status(
          "Checking target " + (r.verified + 1) + " of " + r.targets + "…",
        );
        r = await call("step", { request });
        show(r);
        if (!all || !r.added || r.failed) break;
      }
      if (r.failed)
        return "Review failed inputs or receipts. Verified results remain separate.";
      return r.verified === r.targets
        ? "All targets verified."
        : (r.stopped || "Paused") + " · Resume from the last receipt.";
    } finally {
      pause.hidden = true;
    }
  }
  jobs.append(
    group(
      submit(
        "Verify status",
        async () => show(await call("status", { request: requireJob() })),
        "verifyJob",
      ),
      submit("Run one target", () => run(false), "oneTarget"),
      submit("Run remaining", () => run(true), "allTargets", true),
      pause,
      button("Portable exchange →", () => route("transfer")),
    ),
    result,
  );
  transfer.append(
    node(
      "p",
      "Use the same build on both machines. Transfer only between trusted computers. Request files contain private measurements.",
    ),
  );
  jobPicker(transfer);
  const outgoing = block(transfer, "block");
  outgoing.append(
    node("h3", "Send"),
    node(
      "p",
      "Send a request to a second workspace. On that machine, verify the request, run the targets and send back the completed results.",
    ),
  );
  function download(action) {
    return submit(
      action === "outbound" ? "Export request" : "Export verified return",
      async () => {
        const packet = await call(action, { request: requireJob() });
        save(shorten(packet.request) + "-" + packet.kind + ".json", packet);
        return "Download requested. Check the file before transferring.";
      },
      "send-" + action,
    );
  }
  outgoing.append(group(download("outbound"), download("return")));
  const incoming = block(transfer, "block");
  incoming.append(node("h3", "Receive"));
  file(incoming, "packet", "Request or completed return · JSON", ".json");
  const returns = node("div", null, "output");
  async function receive(action) {
    const result = await call(action, {
      request: action === "accept" ? requireJob() : null,
      packet: (await files("packet"))[0],
    });
    state.job = result.request;
    await refresh();
    returns.replaceChildren(node("p", "Request " + result.request));
    return action === "accept"
      ? result.added + " new results attached. Identical results were skipped."
      : "Request verified. Check the pilot before starting.";
  }
  incoming.append(
    group(
      submit("Import request", () => receive("receive"), "receive"),
      submit(
        "Verify and attach return",
        () => receive("accept"),
        "accept",
        true,
      ),
    ),
    returns,
  );
  state.republish.set("requests", () => {
    const before = new Set(checked());
    available.replaceChildren();
    for (const s of state.data.sources.filter((s) => s.ready)) {
      field(
        available,
        "select-" + s.id,
        sourceLabel(s),
        s.id,
        "checkbox",
      ).checked = before.has(s.id);
    }
    if (!available.childElementCount)
      available.append(
        node(
          "p",
          "No prepared observations yet. Import a light curve or use the simulation.",
        ),
      );
    redraw();
  });
}
bench.setup();
