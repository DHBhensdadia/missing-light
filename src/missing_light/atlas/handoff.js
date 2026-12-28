function handoffDesk(s) {
  const {
    page,
    submit,
    control,
    start,
    perform,
    request,
    field,
    file,
    group,
    more,
    facts,
    block,
    table,
    upload,
    read,
    collect,
    fmt,
    download,
    detailed,
    small,
    menu,
    draw,
    scale,
    span,
    track,
  } = s;
  page(
    "export",
    (host) => {
      host.append(
        submit(
          "Build simulated case",
          () => start("export"),
          "buildDemo",
          true,
        ),
      );
      const own = more(host, "Prepare a measurement from visits");
      const spec = upload(own, "folioSpec", "Prepared visits · JSON"),
        files = upload(own, "folioFiles", "All named tables", true);
      const inputs = block(own);
      const signal = field(inputs, "shortID", "Signal ID"),
        kind = field(inputs, "dataKind", "Origin", "simulation", [
          "simulation",
          "observation",
        ]),
        origin = field(inputs, "folioClock", "Clock", "unknown", [
          "unknown",
          "fixed",
          "searched",
        ]);
      const clock = ["Epoch · JD TDB", "Period · d", "Duration · h"].map(
        (k, i) => field(inputs, "folioT" + i, k),
      );
      const author = field(inputs, "folioAuthor", "Author"),
        reason = field(inputs, "folioReason", "Reason");
      small(
        own,
        "Use plain filenames and retain explicit exposure masks. Flux state is inferred. Use the terminal to specify dilution or extend a revision.",
      );
      own.append(
        submit(
          "Build private case",
          async () =>
            start("export", {
              manifest: await read(spec.files[0]),
              files: await collect(files),
              request: {
                signal: signal.value,
                kind: kind.value,
                origin: origin.value,
                clock: clock.map((x) => x.value),
                state: "auto",
                host: null,
                author: author.value,
                reason: reason.value,
              },
            }),
          "buildCase",
        ),
      );
      const recv = more(host, "Verify a received measurement");
      const zip = file(
          recv,
          "receiptFile",
          "Complete measurement · ZIP",
          ".zip",
        ),
        hash = field(
          recv,
          "receiptHash",
          "Expected manifest SHA-256 from a trusted channel",
        );
      const receipt = block(recv, "");
      const clear = () => receipt.replaceChildren();
      zip.onchange = hash.oninput = clear;
      recv.append(
        submit(
          "Recompute received copy",
          async () => {
            clear();
            const check = await request("recipient", {
              file: await read(zip.files[0]),
              expect: hash.value.trim(),
            });
            if (check.verified)
              small(
                receipt,
                "Verified here · " +
                  check.revisions +
                  " revision(s) · " +
                  check.sha256,
                "condition",
              );
            return "Local copy reproduced. Confirm the recipient separately.";
          },
          "verifyCopy",
        ),
      );
      recv.append(receipt);
      const survey = more(host, "Export a survey table");
      const data = upload(survey, "surveyXml", "Release · JSON");
      small(
        survey,
        "This scientific table contains join keys. Keep it private.",
      );
      survey.append(
        submit(
          "Save survey VOTable",
          async () =>
            download("survey-table", { file: await read(data.files[0]) }),
          "downloadSurvey",
        ),
      );
    },
    (out, d, meta) => {
      const fit = d.fit;
      out.append(node("h2", d.meta.target + " · " + d.meta.request.signal));
      small(
        out,
        d.meta.request.kind +
          " · " +
          fit.status +
          " · " +
          fit.sectors.length +
          " visits",
        "condition",
      );
      const review = block(out, "instrument");
      const selected = field(review, "fileType", "Contents to issue", "case", [
        ["case", "Reusable case · ZIP"],
        ["report.html", "Short report · HTML"],
        ["events.xml", "Events · VOTable"],
        ["exposures.xml", "Exposures · VOTable"],
      ]);
      const body = block(review, "");
      function preview() {
        body.replaceChildren();
        const v = selected.value,
          full = v === "case";
        const contents = d.files.filter((f) => full || f.name === v);
        small(
          body,
          full
            ? "Includes source tables, masks, measurements, report, author and history. Keep private."
            : "Only the selected file travels. Identifiers or measurements remain present. A single file cannot reproduce the full case.",
          "caution",
        );
        table(
          body,
          "Selected contents",
          ["File", "Bytes", "SHA-256 prefix"],
          [
            ...(full ? [["manifest.json", "—", d.sha256.slice(0, 14)]] : []),
            ...contents.map((f) => [
              "v01/" + f.name,
              f.bytes,
              f.sha256.slice(0, 14),
            ]),
          ],
        );
        if (full) small(body, "Manifest SHA-256 · " + d.sha256, "condition");
        body.append(
          submit(
            "Recheck and download",
            () => download("send", { kind: v, expect: d.sha256 }, meta),
            "deliver",
            true,
          ),
        );
        small(
          body,
          "Built locally · no recipient confirmation. Send the expected manifest digest separately.",
        );
      }
      selected.onchange = preview;
      preview();
      const dep = fit.aggregate?.depth?.input;
      if (dep)
        facts(out, [
          [
            "Measured loss",
            fmt(dep.ppm, 2) + " ± " + fmt(dep.error_ppm, 2) + " ppm",
          ],
          ["Period", fmt(fit.trial.period_days, 7) + " d"],
        ]);
      detailed(
        out,
        "folio",
        { mode: "case", meta: d.meta, fit },
        "Inspect short report",
      );
      control(out, "practice");
    },
  );
  function profiles(host, values) {
    const p = more(host, "Compare two exposure-averaged profiles");
    const g = draw(
      p,
      "Synthetic half-hour exposure means on a common flux scale",
      234,
    );
    const x = scale([-2.8, 2.8], 88, 778),
      y = scale([-15000, 0], 189, 38);
    for (const n of [0, -7500, -15000]) {
      g.line(88, y(n), 778, y(n));
      g.text(77, y(n) + 4, n, "end");
    }
    values.forEach((q, i) => {
      for (const [a, b] of q.means) {
        g.line(x(a - 0.25), y(b), x(a + 0.25), y(b), i ? "whisker" : "marker");
        g.dot(x(a), y(b), i ? 4 : 2, i ? "rivalDot" : "datum");
      }
    });
    g.text(12, 18, "Relative flux · ppm");
    g.text(88, 220, "−2.8 h");
    g.text(433, 220, "Midpoint", "middle");
    g.text(778, 220, "+2.8 h", "end");
    table(
      p,
      "Simulated shapes",
      ["Mark", "Depth · ppm", "Total · h", "Ingress · h", "Flat · h"],
      values.map((v, i) => [
        i ? "Ring" : "Point",
        v.depth,
        v.total,
        v.slope,
        v.flat,
      ]),
    );
    small(
      p,
      "Each mark spans a 30-minute exposure. Similar depths can have different ingress times. These examples are separate from the exercise.",
    );
  }
  page(
    "practice",
    (host) => {
      host.append(
        submit(
          "Start two practice cases",
          () => start("practice"),
          "practiceStart",
          true,
        ),
      );
      small(
        host,
        "Practice only · known simulated systems. Reopening keeps your answers. Starting again is repeat practice and cannot count as a blind assessment.",
      );
    },
    (out, d) => {
      out.append(
        node(
          "h2",
          [
            "Practice · exposure support",
            "Practice · timing support",
            "Practice · answer review",
          ][d.step],
        ),
      );
      if (d.feedback) {
        const rows = d.feedback.flatMap((round, i) =>
          round.map((v, j) => [
            ["Window", "Timing"][i] + " " + (j + 1),
            v.decision,
            v.reason,
            v.expected,
            v.explanation,
            v.credit,
          ]),
        );
        small(
          out,
          "Revealed · " +
            rows.reduce((n, r) => n + r[5], 0) +
            " / " +
            rows.length +
            " supported decisions. These judgements remain separate from evaluation.",
          "condition",
        );
        table(
          out,
          "Sealed decisions",
          ["Case", "Action", "Reason", "Expected", "Evidence", "Credit"],
          rows,
        );
        d.feedback.forEach((round, i) =>
          round.forEach((v, j) =>
            small(out, (i ? "Timing " : "Window ") + (j + 1) + " · " + v.note),
          ),
        );
        profiles(out, d.profiles);
        return;
      }
      const v = d.packet;
      small(
        out,
        v.step
          ? "Require three measured centres, χ² ≤ 4 × (centres − 2) and maximum absolute standardized residual ≤ 4."
          : "Check each flank for five complete exposures, then require three inside. Intervals straddling a contact are excluded.",
        "condition",
      );
      const fields = v.cards.map((card, i) => {
        const p = block(out, "instrument");
        p.append(
          node(
            "h3",
            "Case " +
              (i + 1) +
              " · " +
              (v.step ? "Measured centres" : "First predicted crossing"),
          ),
        );
        if (!v.step) {
          const pts = card.points;
          const g = draw(
              p,
              "Individual exposures and trial interval. Time in hours, relative flux in ppm",
              219,
            ),
            x = scale([-2 * card.width, 2 * card.width], 103, 796);
          const range = span(pts.map((q) => q.y)),
            y = scale(range, 173, 32);
          g.box(
            x(-card.width / 2),
            22,
            x(card.width / 2) - x(-card.width / 2),
            158,
            "trialBand",
          );
          for (const h of [-card.width / 2, card.width / 2])
            g.line(x(h), 22, x(h), 180, "contactMark");
          for (const a of pts)
            g.line(x(a.x - a.half), y(a.y), x(a.x + a.half), y(a.y), "reading");
          g.text(10, 16, "Flux · ppm");
          g.text(92, 37, fmt(range[1], 0), "end");
          g.text(92, 177, fmt(range[0], 0), "end");
          for (const h of [-2, 0, 2])
            g.text(
              x(h * card.width),
              206,
              fmt(h * card.width, 2) + " h",
              h < 0 ? "start" : h > 0 ? "end" : "middle",
            );
          small(
            p,
            "Complete exposures · before " +
              card.counts[0] +
              " / inside " +
              card.counts[1] +
              " / after " +
              card.counts[2],
            "condition",
          );
        } else {
          table(
            p,
            "Measured centres " + (i + 1),
            ["Cycle", "Elapsed · d", "Uncertainty · d"],
            card.times.map((v) => [
              v.cycle,
              fmt(v.elapsed, 7),
              fmt(v.error, 7),
            ]),
          );
          small(
            p,
            card.diagnostics
              ? "χ² " +
                  fmt(card.diagnostics.chi2) +
                  " · peak |z| " +
                  fmt(card.diagnostics.peak)
              : "Insufficient residual degrees of freedom.",
            "condition",
          );
        }
        const form = block(p);
        const decision = field(form, "learnChoice" + i, "Decision", "", [
          ["", "Choose"],
          ["proceed", "Proceed"],
          ["defer", "Defer"],
        ]);
        const reason = field(form, "learnWhy" + i, "Evidence", "", [
          ["", "Choose a reason"],
          ...Object.entries(v.options),
        ]);
        const note = field(p, "learnNote" + i, "Your observation");
        note.maxLength = 400;
        return () => ({
          ticket: card.ticket,
          decision: decision.value,
          reason: reason.value,
          note: note.value,
        });
      });
      out.append(
        submit(
          v.step ? "Seal and reveal feedback" : "Seal and inspect timing",
          () =>
            perform("practice", "answer", {
              answer: {
                mode: "practice-return",
                step: v.step,
                lesson: v.lesson,
                check: v.check,
                answers: fields.map((f) => f()),
              },
            }),
          "nextPractice",
          true,
        ),
      );
      profiles(out, d.profiles);
    },
  );
  function feed(host, meta) {
    const own = more(
      host,
      meta ? "Read the next local batch" : "Start a local arrival register",
    );
    const src = upload(own, "feed" + (meta ? "More" : "Start"), "Feed · JSON"),
      files = upload(
        own,
        "inventory" + (meta ? "More" : "Start"),
        "Referenced inventory files if required",
        true,
      );
    own.append(
      submit(
        "Reconcile notices",
        async () => {
          const data = {
            file: await read(src.files[0]),
            files: await collect(files),
          };
          return meta
            ? perform("monitor", "ingest", data)
            : start("monitor", { watch: true, ...data });
        },
        meta ? "feedAppend" : "feedOpen",
      ),
    );
  }
  page(
    "monitor",
    (host) => {
      host.append(
        group(
          submit(
            "Compare releases",
            () => start("monitor"),
            "releaseDemo",
            true,
          ),
          submit(
            "Change population only",
            () => start("monitor", { example: true, mixture: true }),
            "mixDemo",
          ),
          submit(
            "Simulate late notices",
            () => start("monitor", { example: true, watch: true }),
            "noticeDemo",
          ),
        ),
      );
      small(
        host,
        "Local batches only. No background polling, messages or continuous coverage.",
      );
      const own = more(host, "Compare my releases");
      const prev = upload(own, "olderRelease", "Earlier release · JSON"),
        next = upload(own, "laterRelease", "Later release · JSON");
      own.append(
        submit(
          "Match and compare",
          async () =>
            start("monitor", {
              previous: await read(prev.files[0]),
              current: await read(next.files[0]),
            }),
          "releaseFile",
        ),
      );
      feed(host);
    },
    (out, d, meta) => {
      if (d.watch) {
        const w = d.watch;
        out.append(node("h2", w.stream + " · through batch " + w.cursor));
        small(
          out,
          w.gaps.length
            ? "Provisional · missing batches " + w.gaps.join(", ")
            : "Consecutive through " + w.through + " · later coverage unknown",
          w.gaps.length ? "caution" : "condition",
        );
        const strip = block(out, "noticeStrip");
        const gaps = new Set(w.gaps);
        for (
          let j = Math.max(1, w.cursor - 10);
          j <= Math.min(w.through, w.cursor + 60);
          j++
        ) {
          const cell = node("span", String(j));
          cell.dataset.state = gaps.has(j)
            ? "gap"
            : j > w.cursor
              ? "pending"
              : "received";
          strip.append(cell);
        }
        if (!w.restored)
          small(
            out,
            w.added_batches.length +
              " new batches · " +
              w.duplicates +
              " duplicate notices · " +
              w.superseded.length +
              " earlier interpretations superseded",
            "condition",
          );
        if (meta.example)
          out.append(
            submit(
              "Apply backfill",
              () => perform("monitor", "ingest"),
              "backfill",
              true,
            ),
          );
        else feed(out, meta);
        const info = block(out, "");
        const events = w.events;
        function list(offset) {
          info.replaceChildren();
          small(info, "Observed history · " + events.length + " changes");
          table(
            info,
            "Reconciled changes",
            [
              "Batch",
              "Target",
              "Sector",
              "Product",
              "Change",
              "Previous",
              "Current",
            ],
            events
              .slice(offset, offset + 30)
              .map((v) => [
                v.seq,
                v.target,
                v.sector,
                v.product,
                v.kind,
                v.old,
                v.new,
              ]),
          );
          if (offset) info.append(button("Earlier", () => list(offset - 30)));
          if (events.length > offset + 30)
            info.append(button("Later", () => list(offset + 30)));
        }
        list(0);
        const missing = w.coverage.filter((v) => v.missing.length);
        if (missing.length)
          table(
            more(out, "Missing target products"),
            "Coverage gaps",
            ["Sector", "Product", "Missing"],
            missing.map((v) => [v.sector, v.product, v.missing.join(", ")]),
          );
        return;
      }
      const v = d.assessment,
        a = v.comparison,
        dr = a.drift,
        c = dr.controls;
      out.append(node("h2", "What changed on the same systems?"));
      small(
        out,
        a.changes.length +
          " matched · " +
          a.added.length +
          " added · " +
          a.removed.length +
          " removed · " +
          a.reopen.length +
          " for reinspection",
        "condition",
      );
      const g = draw(
        out,
        "Error fractions before and after on all evaluated and paired control records",
        167,
      );
      const x = scale([0, 1], 222, 781);
      const rows = [
        ["All evaluated", dr.before, dr.after],
        ["Matched controls", c.before, c.after],
      ];
      for (const [i, [name, prior, after]] of rows.entries()) {
        const y = 38 + i * 52;
        g.text(10, y + 4, name);
        g.line(x(0), y, x(1), y);
        if (prior.error_rate != null)
          g.dot(x(prior.error_rate), y - 6, 6, "rivalDot");
        if (after.error_rate != null) g.dot(x(after.error_rate), y + 6, 5);
      }
      g.text(222, 137, "0  ·  error fraction, ring earlier and point later");
      g.text(781, 137, "1", "end");
      table(
        out,
        "Release populations",
        ["Cohort", "Earlier errors / evaluated", "Later errors / evaluated"],
        rows.map(([name, l, r]) => [
          name,
          l.errors + " / " + l.evaluated,
          r.errors + " / " + r.evaluated,
        ]),
      );
      small(
        out,
        c.paired +
          " paired · " +
          c.fixes +
          " fixed · " +
          c.harms +
          " harmed · exact p " +
          fmt(c.exact_p, 5) +
          ". Composition can change aggregate error rates independently of the analysis.",
        "caution",
      );
      table(
        more(out, "Population shift"),
        "Total variation",
        ["Attribute", "Total variation"],
        Object.entries(dr.population).map(([k, v]) => [
          k,
          fmt(v.total_variation, 5),
        ]),
      );
      if (a.changes.length) {
        const h = block(out, "instrument"),
          first = Math.max(
            0,
            a.changes.findIndex((v) => v.affected),
          );
        const pick = field(
          h,
          "changeCase",
          "Matched signal",
          String(first),
          menu(a.changes, (q) => q.id + " · " + q.status),
        );
        const result = block(h, "");
        function update() {
          const q = a.changes[+pick.value];
          result.replaceChildren();
          small(
            result,
            q.id + " · " + q.status + (q.reopen ? " · reconsider" : ""),
            "condition",
          );
          const measurement = (v) =>
            typeof v === "number"
              ? fmt(v, 7)
              : typeof v === "boolean"
                ? v
                  ? "Yes"
                  : "No"
                : v;
          table(
            result,
            "One change at a time",
            ["Measurement", "Earlier", "Later", "Isolated changes"],
            q.changed.map((k) => [
              k.replaceAll("_", " "),
              measurement(q.before[k]),
              measurement(q.after[k]),
              q.isolated[k]?.join(", ") || "Combined",
            ]),
          );
          if (!q.changed.length) small(result, "No changed measurements.");
        }
        pick.onchange = update;
        update();
      }
      detailed(out, "survey_review", v);
      control(out, "queue");
    },
  );
}
