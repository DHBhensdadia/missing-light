// Keep each comparison attached to the frozen study that supplied its denominators.
function validationViews(s) {
  const { task, pages, stored, block, output, handlers, fmt } = s;
  const warning =
    "Transfer limit · IMP08. Correlated noise crossed nominal thresholds in 19/24 and 20/24 controls. Search amplitudes are conditional. Recheck the grid, observation window and noise before using either result.";
  const interval = (a, k = 1, n = 3) =>
    a
      ? fmt(k * a[1], n) +
        " [" +
        fmt(k * a[0], n) +
        ", " +
        fmt(k * a[2], n) +
        "]"
      : "Withheld";
  const indices = (items, fn) => items.map((v, i) => [String(i), fn(v, i)]);
  function setup(k, kinds, controls, draw) {
    const page = task(k);
    page.classList.add("signalPage", "diagnostic", "validation");
    page.append(node("p", pages[k].question, "studyQuestion"));
    stored(k, kinds);
    controls(page);
    const out = output(k);
    handlers[k] = (item) => {
      out.replaceChildren();
      out.append(
        node(
          "p",
          item.kind + "  /  " + s.shorten(item.id) + " · " + item.stamp,
          "condition",
        ),
      );
      draw(out, item);
    };
  }
  const ui = { ...s, setup, warning, interval, indices };
  uncertaintyStudy(ui);
  referenceStudy(ui);
  pairedStudy(ui);
  sensitivityStudy(ui);
  populationStudy(ui);
}

function uncertaintyStudy(s) {
  const {
    setup,
    block,
    field,
    fmt,
    group,
    submit,
    perform,
    more,
    state,
    option,
    route,
    report,
    warning,
    table,
    indices,
    draw,
    span,
    scale,
    track,
    nearest,
    file,
    read,
    attachments,
    decimal,
    shorten,
    interval,
  } = s;
  const key = "uncertainty";
  setup(
    key,
    ["alarm", "interval"],
    (page) => {
      const choice = field(
        page,
        "alarmInput",
        "Observation and search",
        "demo",
        [["demo", "Simulation · five visits"]],
      );
      state.republish.set("alarmSource", () => {
        const old = choice.value;
        choice.replaceChildren();
        option(choice, "demo", "Simulation · five visits");
        option(choice, "file", "Prepared search and tables");
        for (const r of state.data.runs)
          if (r.kind === "periodic")
            option(
              choice,
              r.id,
              "Saved search · " + shorten(r.id) + " / " + r.stamp,
            );
        if ([...choice.options].some((o) => o.value === old))
          choice.value = old;
      });
      const input = block(page);
      const manifest = file(
        input,
        "alarmSpec",
        "Periodic search · JSON",
        ".json",
      );
      const files = file(
        input,
        "alarmFiles",
        "All source tables",
        ".json",
        true,
      );
      const priors = file(
        input,
        "auditPriors",
        "Optional paired stellar priors · JSON",
        ".json",
      );
      const settings = more(page, "Search family and noise model");
      const grid = block(settings);
      field(grid, "replicas", "Replicas per law", 39, "number");
      field(grid, "blockSizes", "Block lengths · samples", "4, 12");
      field(grid, "alarmSeed", "Seed", 928, "number");
      const family = field(grid, "noiseFamily", "Search branches", "family", [
        ["family", "Raw, linear and cap-bright"],
        ["raw", "Raw only"],
        ["linear", "Linear only"],
        ["cap-bright", "Cap bright only"],
      ]);
      field(grid, "minDays", "Replace lower period · d", "", "number");
      field(grid, "maxDays", "Replace upper period · d", "", "number");
      field(grid, "cutScore", "Replace threshold", "", "number");
      settings.append(
        node(
          "p",
          "Blank limits retain the original grid. Every new run recomputes the null samples. Count only the procedures actually tried.",
          "keyline",
        ),
      );
      const params = more(page, "Conditional fit and prior challenge");
      const form = block(params);
      const clock = [
        ["epoch", "Trial epoch · JD TDB", "2457001"],
        ["period", "Period · d", "3.2"],
        ["hours", "Duration · h", "2.7"],
      ].map(([k, title, v]) => field(form, "audit-" + k, title, v));
      field(form, "correlationTime", "Correlation · minutes", 10, "number");
      choice.onchange = () => {
        input.hidden = choice.value !== "file";
        for (const [i, q] of clock.entries())
          q.value = choice.value === "demo" ? ["2457001", "3.2", "2.7"][i] : "";
      };
      choice.onchange();
      s.state.inspectAlarm = (record, clock) => {
        choice.value = record.id;
        choice.onchange();
        for (const id of ["minDays", "maxDays", "cutScore"]) $(id).value = "";
        if (clock)
          for (const [i, v] of clock.entries())
            $("audit-" + ["epoch", "period", "hours"][i]).value = v;
        family.value = "raw";
        settings.open = true;
        stale();
        route(key);
      };
      const stale = () => {
        const out = page.querySelector(".signalOutput");
        if (out?.children.length)
          out.replaceChildren(
            node(
              "p",
              "Settings changed. Run the new experiment or reopen saved evidence.",
              "caution",
            ),
          );
      };
      for (const section of [choice, settings, params, input])
        section.addEventListener("input", stale);
      async function run(mode) {
        const source = choice.value;
        const data =
          source === "demo"
            ? { example: true }
            : source === "file"
              ? await attachments(manifest, files)
              : { run: source };
        const low = s.get("minDays"),
          high = s.get("maxDays");
        if (low || high) data.range = [decimal("minDays"), decimal("maxDays")];
        if (s.get("cutScore")) data.threshold = decimal("cutScore");
        data.blocks = s.get("blockSizes").split(",").map(Number);
        data.seed = decimal("alarmSeed");
        if (mode === "alarm") {
          data.trials = decimal("replicas");
          data.branches =
            family.value === "family"
              ? ["raw", "linear", "cap-bright"]
              : [family.value];
        } else {
          data.tau = decimal("correlationTime");
          data.clock = clock.map((q) => q.value.trim());
          if (data.clock.some((v) => !v)) {
            params.open = true;
            throw Error(
              "Supply an epoch, period and duration in Conditional fit.",
            );
          }
          if (source === "file" && priors.files.length)
            data.assumptions = await read(priors.files[0]);
        }
        s.status(
          mode === "alarm"
            ? "Repeating the declared search for each noise law…"
            : "Comparing noise scales and host assumptions…",
        );
        return perform(key, mode, data);
      }
      page.append(
        group(
          submit("Replay search", () => run("alarm"), "replayNoise", true),
          submit("Audit fit", () => run("interval"), "auditFit"),
          button("Period search", () => route("search")),
        ),
      );
    },
    (out, item) => {
      const d = item.result;
      out.append(
        node(
          "h2",
          d.mode === "search"
            ? "How often did noise reach this peak?"
            : "How stable is this measurement?",
        ),
        node("p", d.target + " · " + d.status + " · seed " + d.seed),
      );
      if (item.parent)
        out.append(
          node(
            "p",
            "From " +
              shorten(item.parent) +
              " · " +
              d.source_count +
              (d.source_count === 1 ? " visit · " : " visits · ") +
              d.mask_count +
              " masked cadences. Replayed only on the displayed search family.",
            "keyline",
          ),
        );
      if (d.mode === "search") {
        const grid = d.grid;
        out.append(
          node(
            "p",
            grid.period_days.join("–") +
              " d · " +
              d.periods +
              " periods · " +
              grid.duration_hours.join(", ") +
              " h · " +
              d.branches.join(" / ") +
              " · " +
              shorten(d.experiment),
            "condition",
          ),
        );
        const laws = d.nulls;
        if (laws.length) {
          const art = block(out, "instrument");
          const model = field(
            art,
            "noiseLaw",
            "Noise law",
            "0",
            indices(laws, (r) => r.label),
          );
          const strip = block(art, "");
          function display() {
            const law = laws[+model.value],
              t = law.tail;
            strip.replaceChildren();
            if (!t) {
              strip.append(node("p", law.status, "caution"));
              return;
            }
            const values = laws
              .flatMap((v) => v.results?.map((r) => r.maximum) ?? [])
              .filter(Number.isFinite);
            const max = Math.max(1, d.threshold, d.observed.maximum, ...values);
            const x = scale([0, max], 40, 784);
            const plot = draw(
              strip,
              "One dot per null maximum, stacked by score. A vertical mark shows the threshold and a ring shows the observed maximum.",
              221,
            );
            const binned = Array(78).fill(0),
              points = law.results.map((v, i) => ({
                v,
                i,
                x: x(v.maximum),
                j: binned[Math.min(77, Math.floor((78 * v.maximum) / max))]++,
              }));
            const gap = Math.min(9, 116 / Math.max(1, ...binned));
            plot.text(40, 23, "Threshold  " + fmt(d.threshold, 2));
            plot.text(
              784,
              23,
              "Observed  " + fmt(d.observed.maximum, 2),
              "end",
            );
            plot.line(40, 173, 784, 173);
            plot.line(x(d.threshold), 37, x(d.threshold), 180, "contactMark");
            for (const p of points) {
              p.y = 164 - gap * p.j;
              plot.dot(
                p.x,
                p.y,
                3,
                p.v.maximum >= d.threshold ? "rivalDot" : "datum",
              );
            }
            plot.line(
              x(d.observed.maximum),
              40,
              x(d.observed.maximum),
              173,
              "observedLine",
            );
            plot.dot(x(d.observed.maximum), 173, 6, "anchor");
            plot.text(40, 204, "0");
            plot.text(410, 204, "Maximum score", "middle");
            plot.text(784, 204, fmt(max, 2), "end");
            const pin = plot.dot(0, 0, 7, "anchor"),
              slider = track(
                strip,
                "Inspect ordered null trial",
                points.length,
                "replica",
                0,
                inspect,
              );
            const readout = block(strip, "nativeReading");
            points.sort((a, b) => a.v.maximum - b.v.maximum);
            function inspect(i) {
              const p = points[i];
              slider.value = i;
              pin.setAttribute("cx", p.x);
              pin.setAttribute("cy", p.y);
              readout.textContent =
                "Run " +
                (p.i + 1) +
                " · " +
                p.v.winner +
                " · " +
                fmt(p.v.maximum, 4) +
                " · " +
                (p.v.maximum >= d.threshold
                  ? "crossed threshold"
                  : "below threshold");
              slider.setAttribute("aria-valuetext", readout.textContent);
            }
            plot.pick((u, v) =>
              inspect(
                points.indexOf(
                  nearest(points, (p) => Math.hypot(u - p.x, v - p.y)),
                ),
              ),
            );
            inspect(points.length - 1);
            strip.append(
              node(
                "p",
                t.exceedances +
                  " / " +
                  t.trials +
                  " reached the observed maximum · " +
                  law.crossings +
                  " / " +
                  t.trials +
                  " crossed threshold",
                "condition",
              ),
              node(
                "p",
                "Raw 95% Wilson bounds " +
                  t.wilson95.map((q) => fmt(q * 100, 3) + "%").join(" – ") +
                  " · adjusted rank " +
                  fmt(t.rank, 6) +
                  " · minimum resolution " +
                  fmt(t.resolution, 6) +
                  ". A finite experiment cannot establish zero risk.",
                "keyline",
              ),
            );
          }
          model.onchange = display;
          display();
          table(
            out,
            "Noise comparison",
            ["Noise law", "At peak", "At threshold", "Trials", "Rank"],
            laws.map((l) => [
              l.label,
              l.tail?.exceedances,
              l.crossings,
              l.tail?.trials,
              fmt(l.tail?.rank, 6),
            ]),
          );
        } else
          out.append(
            node("p", "No supported maximum. Calibration withheld.", "caution"),
          );
        const support = more(out, "Search branches at the observed peak");
        table(
          support,
          "Observed search coverage",
          ["Branch", "Phases", "Winning period · d", "Score", "Assessment"],
          d.observed.branches.map((v) => [
            v.branch,
            v.phases,
            fmt(v.peak?.period, 7),
            fmt(v.peak?.score, 4),
            v.status,
          ]),
        );
        out.append(node("p", warning, "caution"));
      } else {
        const c = d.clock;
        out.append(
          node(
            "p",
            c.epoch +
              " JD TDB · " +
              fmt(c.period_days, 7) +
              " d · " +
              fmt(c.hours) +
              " h · " +
              c.origin,
          ),
        );
        const usable = d.fits.filter((q) => q.intervals);
        if (usable.length) {
          const art = block(out, "instrument"),
            pick = field(
              art,
              "fitQuantity",
              "Conditional intervals",
              "k",
              Object.keys(usable[0].intervals.marginal),
            ),
            body = block(art, "");
          function paint() {
            body.replaceChildren();
            const vals = usable.map((a) => a.intervals.marginal[pick.value]);
            const x = scale(span(vals.flat()), 285, 773);
            const graph = draw(
              body,
              "Conditional 95 percent intervals on one scale",
              60 + 44 * vals.length,
            );
            vals.forEach((a, i) => {
              const y = 33 + i * 44,
                q = usable[i];
              graph.text(
                12,
                y + 4,
                fmt(q.tau_min) + " min · f " + fmt(q.fraction, 4),
              );
              graph.line(285, y, 773, y);
              graph.line(x(a[0]), y, x(a[2]), y, "whisker");
              graph.dot(x(a[1]), y, 5, "datum");
            });
            graph.text(
              285,
              46 + 44 * vals.length,
              fmt(Math.min(...vals.flat()), 5),
            );
            graph.text(
              773,
              46 + 44 * vals.length,
              fmt(Math.max(...vals.flat()), 5),
              "end",
            );
            table(
              body,
              "Conditional intervals",
              ["Correlation · min", "Flux fraction", "Median [95%]"],
              usable.map((a, i) => [
                a.tau_min,
                a.fraction,
                interval(vals[i], 1, 5),
              ]),
            );
          }
          pick.onchange = paint;
          paint();
        }
        for (const q of d.fits)
          if (!q.intervals || q.warnings.length)
            out.append(
              node(
                "p",
                fmt(q.tau_min) +
                  " min · " +
                  q.status +
                  " · " +
                  (q.warnings || []).join(" "),
                "caution",
              ),
            );
        const ranking = d.assumptions.ranking;
        if (ranking)
          table(
            out,
            "Prior sensitivity",
            ["Prior change", "Leader", "Reversal"],
            [
              ["Baseline", ranking.baseline.leaders.join(", "), "—"],
              ...ranking.changes.map((q) => [
                q.name,
                q.leaders.join(", "),
                q.reversal ? "Yes" : "No",
              ]),
            ],
          );
        if (d.budgets?.length)
          table(
            out,
            "Uncertainty budget",
            ["Minutes", "Within", "Between", "Total variance"],
            d.budgets.map((q) => [
              q.tau_min,
              fmt(q.budget?.within, 6),
              fmt(q.budget?.between, 6),
              fmt(q.budget?.variance, 6),
            ]),
          );
        out.append(
          node(
            "p",
            "k is the radius ratio. f is the assumed host flux fraction. The radius variance is in log space and retains covariance. These intervals condition on the supplied clock.",
            "keyline",
          ),
        );
      }
      out.append(
        group(
          button("Controlled trials →", () => route("trials")),
          button("Physical interpretation", () => route("fit")),
        ),
      );
      report(out, item, "reliability", d);
    },
  );
}

function referenceStudy(s) {
  const {
    setup,
    block,
    field,
    fmt,
    group,
    submit,
    perform,
    more,
    route,
    report,
    table,
    indices,
    file,
    read,
    save,
  } = s;
  const k = "reference";
  setup(
    k,
    ["cohort", "collision"],
    (page) => {
      page.append(
        group(
          submit(
            "Freeze simulated split",
            () => perform(k, "cohort", { example: true }),
            "splitDemo",
            true,
          ),
          submit(
            "Try an unsafe split",
            () => perform(k, "cohort", { example: true, collision: true }),
            "splitTest",
          ),
        ),
      );
      const inputs = more(page, "Group a reference collection");
      inputs.append(
        node(
          "p",
          "Use a dated reference snapshot with observations. Optionally merge a TOI extract on the same BJD_unspecified clock. A proposal must cover every observation in the same snapshot.",
        ),
      );
      const source = file(
        inputs,
        "refStudy",
        "Reference collection · JSON",
        ".json",
      );
      const catalogue = file(
        inputs,
        "refCSV",
        "Optional TOI extract · CSV",
        ".csv",
      );
      const attachmentsForAudit = () => s.attachments(source, tables);
      const tables = file(
        inputs,
        "refTables",
        "Optional numeric audit · all ID.json files",
        ".json",
        true,
      );
      const audit = file(
        inputs,
        "refProposal",
        "Optional proposed assignments · JSON",
        ".json",
      );
      inputs.append(
        submit(
          "Audit and freeze",
          async () =>
            perform(k, "cohort", {
              file: await read(source.files[0]),
              files: tables.files.length
                ? (await attachmentsForAudit()).files
                : [],
              catalogue: catalogue.files.length
                ? await read(catalogue.files[0])
                : null,
              proposal: audit.files.length ? await read(audit.files[0]) : null,
            }),
          "freezeCohort",
        ),
      );
    },
    (out, item) => {
      const d = item.result,
        b = d.blocked;
      out.append(
        node("h2", b ? "Split refused" : "Groups fixed at " + d.as_of),
      );
      out.append(
        node(
          "p",
          d.verified
            ? d.verified.verified +
                " tables checked for repeated samples and shared sources."
            : "Manifest only · numeric duplicates and shared upstream files have not been checked.",
          "keyline",
        ),
      );
      if (!d.groups.length) {
        out.append(node("p", "No observations to allocate.", "caution"));
        return;
      }
      const first = b
        ? d.groups.findIndex((q) => q.rows.some((r) => r.id === b.member))
        : 0;
      if (b)
        out.append(
          node(
            "p",
            b.member +
              (b.partner
                ? " and " + b.partner + " cannot be separated. "
                : " has an unsafe assignment. ") +
              b.reason,
            "caution",
          ),
        );
      const art = block(out, "instrument");
      const choice = field(
        art,
        "linkedGroup",
        "Observe a dependency group",
        String(first),
        indices(
          d.groups,
          (v, i) =>
            "Group " + (i + 1) + " · " + v.rows[0].target + " / " + v.role,
        ),
      );
      const lanes = block(art, "roleLanes");
      const inspect = block(art, "");
      const links = [];
      for (const [role, title] of [
        ["train", "Train"],
        ["tune", "Tune"],
        ["calibrate", "Calibrate"],
        ["blind", "Blind"],
        ["quarantine", "Quarantine"],
      ]) {
        const lane = block(lanes, "roleLane");
        lane.append(
          node("span", title),
          node("span", String(d.counts[role]), "count"),
        );
        const marks = block(lane, "roleMarks");
        for (const [i, v] of d.groups.entries())
          if (v.role === role) {
            const pick = button("G" + (i + 1) + "  ·  " + v.rows.length, () =>
              select(i),
            );
            pick.setAttribute(
              "aria-label",
              "Group " +
                (i + 1) +
                ", " +
                v.rows.length +
                " observations, " +
                role,
            );
            links.push([pick, i]);
            marks.append(pick);
          }
      }
      function select(i) {
        choice.value = String(i);
        for (const [pick, j] of links)
          pick.setAttribute("aria-pressed", String(j === i));
        const q = d.groups[i];
        inspect.replaceChildren(
          node(
            "p",
            "Group " + (i + 1) + " · " + q.reason + " · " + q.links.join(" / "),
            "condition",
          ),
        );
        table(
          inspect,
          "Linked observations",
          ["Observation", "Target", "Sector", "Derived from"],
          q.rows.map((r) => [
            r.id,
            r.target,
            r.sector,
            r.parents.join(", ") || "—",
          ]),
        );
        const policies = d.policies.filter((a) =>
          q.rows.some((v) => v.target === a.target),
        );
        if (["blind", "quarantine"].includes(q.role))
          inspect.append(
            node(
              "p",
              "Labels withheld. This group is outside the training evidence.",
              "caution",
            ),
          );
        else if (policies.length)
          for (const v of policies) {
            inspect.append(
              node("h3", v.target + " · " + v.signal),
              node("p", "Consensus " + v.agreement + " · latest " + v.latest),
            );
            table(
              inspect,
              "Dated evidence",
              ["Available", "Source", "Claim"],
              v.claims.map((a) => [a.date, a.source, a.label]),
            );
          }
        else
          inspect.append(
            node("p", "No dated claim to compare for these observations."),
          );
      }
      choice.onchange = () => select(+choice.value);
      select(first);
      out.append(
        node(
          "p",
          "Blind boundary · sector " +
            d.first_blind_sector +
            " onward. Empty roles · " +
            (d.empty.join(", ") || "none") +
            ". Grouping cannot verify that observations remained unseen elsewhere.",
          "keyline",
        ),
      );
      if (b)
        out.append(
          group(
            button("Return to conflict", () => select(first)),
            ...(d.example
              ? [
                  submit(
                    "Use grouped split",
                    () => perform(k, "cohort", { example: true }),
                    "fixSplit",
                  ),
                ]
              : []),
          ),
        );
      else
        out.append(
          group(
            button("Save assignments", () =>
              save("assignments.json", {
                snapshot: d.snapshot,
                assignments: d.assignments,
              }),
            ),
            button("Controlled trials →", () => route("trials")),
          ),
        );
      report(out, item, "cohort", null);
    },
  );
}

function pairedStudy(s) {
  const {
    setup,
    block,
    field,
    fmt,
    group,
    submit,
    perform,
    more,
    route,
    report,
    table,
    indices,
    file,
    read,
    attachments,
    draw,
    scale,
    span,
    nearest,
    track,
    shorten,
  } = s;
  const k = "trials";
  setup(
    k,
    ["sealed", "incomplete", "comparison"],
    (page) => {
      page.append(
        group(
          submit(
            "Freeze simulated pair",
            () => perform(k, "seal", { example: true }),
            "freezePair",
            true,
          ),
          button("Reference sets", () => route("reference")),
        ),
      );
      const inputs = more(page, "Blind study · anonymous curves only");
      inputs.append(
        node(
          "p",
          "Select the coordinator’s curves folder contents. Leave the key with the coordinator. Supply frozen predictions or let the desk run box and cap-bright for the empty slots.",
        ),
      );
      const manifest = file(
          inputs,
          "trialInventory",
          "Manifest · JSON",
          ".json",
        ),
        curves = file(
          inputs,
          "trialCurves",
          "Anonymous curves only",
          ".json",
          true,
        );
      const a = file(
          inputs,
          "firstSubmission",
          "A · optional prediction file",
          ".json",
        ),
        b = file(
          inputs,
          "secondSubmission",
          "B · optional prediction file",
          ".json",
        );
      inputs.append(
        submit(
          "Freeze both returns",
          async () => {
            const data = await attachments(manifest, curves);
            return perform(k, "seal", {
              ...data,
              a: a.files.length ? await read(a.files[0]) : null,
              b: b.files.length ? await read(b.files[0]) : null,
            });
          },
          "studyPair",
        ),
      );
      s.sourceFiles(
        k,
        "inject",
        "Open practice · inject into my measurements",
        "Provide a trial design and its observation tables. The known experiment runs both preset methods at one review capacity and compares the results. Use anonymous files above for an independent test.",
      );
    },
    (out, item) => {
      const d = item.result,
        g = d.search;
      out.append(
        node(
          "h2",
          item.kind === "incomplete"
            ? "Comparison withheld"
            : item.kind === "sealed"
              ? "Both returns frozen"
              : "One change at a time",
        ),
        node(
          "p",
          (d.example
            ? "Simulation"
            : d.development
              ? "Open practice"
              : "Submitted study") +
            " · " +
            shorten(d.study) +
            " · threshold " +
            g.threshold +
            " · " +
            g.capacity +
            " reviews per method · " +
            g.periods.length +
            " periods",
          "condition",
        ),
      );
      if (item.kind === "incomplete") {
        out.append(
          node(
            "p",
            "Restore missing rows before scoring. An explicit abstention is a prediction.",
            "caution",
          ),
        );
        table(
          out,
          "Missing predictions",
          ["Method", "Missing curve"],
          d.gaps.flatMap((a) =>
            a.missing.map((id) => [a.arm.toUpperCase(), id]),
          ),
        );
      } else if (item.kind === "sealed") {
        if (d.prior_scores)
          out.append(
            node(
              "p",
              "Already scored in this workspace. Treat further comparisons as repeats.",
              "caution",
            ),
          );
        table(
          out,
          "Frozen predictions",
          ["Method", "Curves", "Abstained", "Receipt"],
          Object.values(d.submissions).map((q) => [
            q.method,
            d.curves,
            q.abstained,
            shorten(q.sha256),
          ]),
        );
        if (d.development)
          out.append(
            node(
              "p",
              "Practice completed. Use the saved comparison for this study.",
            ),
          );
        else {
          const key = d.example
            ? null
            : file(out, "trialKey", "Coordinator’s answer key · JSON", ".json");
          out.append(
            node(
              "p",
              "Opening makes the scored outcomes visible in this workspace. Use separate workspaces for other blind reviewers.",
              "keyline",
            ),
            submit(
              "Score frozen pair",
              async () =>
                perform(k, "compare", {
                  parent: item.id,
                  ...(key ? { file: await read(key.files[0]) } : {}),
                }),
              "scorePair",
              true,
            ),
          );
        }
      } else {
        const art = block(out, "instrument");
        const source = field(
          art,
          "pairTarget",
          "Matched observation",
          "0",
          indices(d.items, (t) => t.target),
        );
        const body = block(art, "");
        function select() {
          body.replaceChildren();
          const i = +source.value,
            x = d.items[i],
            q = d.traces[i];
          body.append(
            node(
              "p",
              x.pre_existing
                ? "Pre-existing signal · excluded from method contrast"
                : x.unsupported
                  ? "Insufficient support · comparison withheld"
                  : (x.matched ? "Matched controls" : "Control mismatch") +
                    " · " +
                    x.stage +
                    " · " +
                    x.support.cycles.length +
                    " sampled cycles",
              x.eligible ? "condition" : "caution",
            ),
          );
          const p = draw(
            body,
            "Original and injected flux share a vertical scale. Lower lane is the loss from the injection.",
            280,
          );
          const t = scale(span(q.time), 55, 790),
            range = span([...q.original, ...q.injected]),
            y = scale(range, 138, 29);
          const loss = q.original.map((v, j) => 1e6 * (v - q.injected[j])),
            z = scale(span([0, ...loss]), 240, 187);
          p.text(55, 19, "Original / injected · normalized flux");
          p.text(790, 150, fmt(range[0], 5), "end");
          p.text(790, 19, fmt(range[1], 5), "end");
          const steps = q.time
            .slice(1)
            .map((v, j) => v - q.time[j])
            .sort((u, v) => u - v);
          const gap = 3 * steps[Math.floor(steps.length / 2)];
          function trace(values, axis, cls) {
            p.g("path", {
              d: values
                .map(
                  (v, j) =>
                    (j && q.time[j] - q.time[j - 1] <= gap ? "L" : "M") +
                    t(q.time[j]).toFixed(2) +
                    " " +
                    axis(v).toFixed(2),
                )
                .join(" "),
              class: cls,
            });
          }
          trace(q.original, y, "baseTrace");
          trace(q.injected, y, "plantTrace");
          p.text(55, 175, "Planted loss · ppm");
          p.text(790, 175, fmt(Math.max(...loss), 1), "end");
          p.line(55, z(0), 790, z(0));
          trace(loss, z, "plantTrace");
          p.text(55, 268, "0 d");
          p.text(790, 268, fmt(q.time.at(-1), 4) + " d", "end");
          const cursor = p.line(0, 26, 0, 245, "hairline");
          const at = track(
            body,
            "Same exposure in both arms",
            q.time.length,
            "pairedRow",
            0,
            move,
          );
          const values = block(body, "nativeReading");
          function move(j) {
            at.value = j;
            cursor.setAttribute("x1", t(q.time[j]));
            cursor.setAttribute("x2", t(q.time[j]));
            values.textContent =
              fmt(q.time[j], 6) +
              " d · " +
              fmt(q.original[j], 7) +
              " → " +
              fmt(q.injected[j], 7) +
              " · loss " +
              fmt(loss[j], 2) +
              " ppm";
            at.setAttribute("aria-valuetext", values.textContent);
          }
          p.pick((u) =>
            move(q.time.indexOf(nearest(q.time, (v) => Math.abs(t(v) - u)))),
          );
          move(loss.indexOf(Math.max(...loss)));
          table(
            body,
            "Paired outcomes",
            ["Method", "Original", "Injection", "Outcome", "Missed centres"],
            ["a", "b"].map((k) => [
              d[k].method,
              x[k].original_match,
              x[k].injection_match,
              x[k].outcome,
              x[k].missed_centers,
            ]),
          );
          const details = more(body, "Nulls, impostors and review decisions");
          table(
            details,
            "Review by condition",
            ["Condition", d.a.method, d.b.method],
            Object.keys(x.a.reviewed).map((h) => [
              h,
              ...[x.a, x.b].map((o) =>
                o.reviewed[h]
                  ? "Reviewed"
                  : o.above_threshold[h]
                    ? "Above cut"
                    : "Below cut",
              ),
            ]),
          );
        }
        source.onchange = select;
        select();
        const pair = d.paired;
        out.append(
          node(
            "p",
            d.eligible +
              " / " +
              d.targets +
              " eligible · " +
              d.unsupported +
              " unsupported · " +
              d.pre_existing +
              " pre-existing · " +
              pair.groups +
              " declared groups",
          ),
        );
        table(
          out,
          "Review capacity",
          [
            "Method",
            "Recovered",
            "Reviews",
            "Tied at cut",
            "Seconds",
            "Peak bytes",
          ],
          [d.a, d.b].map((x) => [
            x.method,
            x.recovered,
            x.reviews,
            x.boundary_ties,
            fmt(x.seconds, 4),
            x.peak_bytes,
          ]),
        );
        out.append(
          node(
            "p",
            (pair.small_sample ? "Small sample. " : "") +
              "Group mean difference B − A " +
              fmt(pair.group_mean_delta, 4) +
              " · 95% interval " +
              (pair.interval95?.map((v) => fmt(v, 4)).join(" to ") ??
                "unavailable") +
              ". A tie does not establish equivalence. Earlier scores here · " +
              d.opened +
              ".",
            "caution",
          ),
        );
        out.append(
          group(button("Trace missed injections →", () => route("recovery"))),
        );
      }
      report(out, item, "trials", null);
    },
  );
}
