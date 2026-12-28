function learningDesk(s) {
  const {
    page,
    field,
    group,
    submit,
    start,
    block,
    upload,
    read,
    more,
    collect,
    small,
    download,
    perform,
    fmt,
    facts,
    control,
    table,
    detailed,
    draw,
    track,
    menu,
    scale,
  } = s;
  page(
    "model",
    (host) => {
      host.append(
        group(
          submit(
            "Start simulated pilot",
            () => start("model"),
            "pilotModel",
            true,
          ),
          submit(
            "Compare orbit views",
            () => start("model", { example: true, orbit: true }),
            "orbitDemo",
          ),
        ),
      );
      const own = more(host, "Use my development and test files");
      small(
        own,
        "Select classifier development and held-out test files. For the independent orbit experiment choose the two views manifests and all named series.",
      );
      const p = block(own);
      const dev = upload(p, "learnData", "Development or train · JSON"),
        test = upload(p, "learnTest", "Held-out test · JSON"),
        series = upload(p, "learnFiles", "Orbit tables only", true);
      own.append(
        group(
          submit(
            "Pilot classifier",
            async () =>
              start("model", {
                development: await read(dev.files[0]),
                test: await read(test.files[0]),
              }),
            "ownModel",
          ),
          submit(
            "Run orbit study",
            async () =>
              start("model", {
                orbit: true,
                train: await read(dev.files[0]),
                test: await read(test.files[0]),
                files: await collect(series),
              }),
            "ownOrbit",
          ),
        ),
      );
    },
    (out, d, meta) => {
      if (d.orbit) {
        const a = d.orbit;
        out.append(node("h2", "Does a longer view change the order?"));
        small(
          out,
          "Rankings on common systems · capacity " +
            a.capacity +
            ". Cross-mission scores are uncalibrated.",
          "caution",
        );
        const bar = block(out, "instrument"),
          names = Object.keys(a.conditions);
        const pick = field(
            bar,
            "orbitCondition",
            "Observation condition",
            names[0],
            names,
          ),
          body = block(bar, "");
        function update() {
          const q = a.conditions[pick.value].overall;
          body.replaceChildren();
          small(
            body,
            q.supported +
              " / " +
              q.total +
              " supported · " +
              q.labelled +
              " labelled",
            "condition",
          );
          const entries = Object.entries(q.methods);
          const g = draw(
            body,
            "Average precision by representation on a scale of zero to one",
            entries.length * 29 + 52,
          );
          entries.forEach(([key, v], i) => {
            const y = 25 + i * 29;
            g.text(12, y + 4, key.replaceAll("_", " "));
            g.line(200, y, 712, y);
            if (v.ap != null) g.box(200, y - 3, v.ap * 512, 6, "datum");
            g.text(790, y + 4, fmt(v.ap), "end");
          });
          g.text(200, entries.length * 29 + 31, "0  ·  average precision");
          g.text(710, entries.length * 29 + 31, "1", "end");
          table(
            body,
            "Method comparison",
            [
              "Representation",
              "Average precision",
              "AUC",
              "Hits",
              "Selected",
              "Held at boundary",
            ],
            entries.map(([k, v]) => [
              k,
              fmt(v.ap),
              fmt(v.auc),
              v.hits,
              v.selected.length,
              v.held,
            ]),
          );
        }
        pick.onchange = update;
        update();
        detailed(out, "orbital", a);
        return;
      }
      if (!d.external) {
        const p = d.request;
        const title = d.progress ? "Development pilot" : "Held-out calibration";
        out.append(node("h2", title));
        const stages = block(out, "studyPhases");
        for (const k of ["train", "calibrate", "test"]) {
          const v = p.split[k];
          const step = block(stages, "");
          step.append(node("span", k), node("strong", v));
        }
        small(
          out,
          "Request " +
            p.request.slice(0, 12) +
            " · grouped split, " +
            p.total +
            " trees",
          "condition",
        );
        if (d.progress) {
          const v = d.progress;
          const art = block(out, "instrument");
          art.append(
            node(
              "h3",
              v.completed + " trees complete · " + v.remaining + " remaining",
            ),
          );
          const progress = node("progress");
          progress.max = p.total;
          progress.value = v.completed;
          progress.setAttribute("aria-label", "Trees complete");
          art.append(progress);
          small(
            art,
            "Checkpoints are local. Reopen the pilot after an interruption. The test labels remain here.",
          );
          art.append(
            group(
              submit(
                "Finish and verify",
                () => perform("model", "finish"),
                "finishModel",
                true,
              ),
              submit(
                "Save portable request",
                () => download("portable", {}, meta),
                "saveRequest",
              ),
            ),
          );
          const transfer = more(out, "Return from a worker");
          small(
            transfer,
            "Extract the request on a trusted machine with the same checkout. Development includes labels. Send only the request folder. Keep the test file here.",
          );
          transfer.append(
            node(
              "pre",
              "missing-light training run request --store worker.sqlite\nmissing-light training export request --store worker.sqlite --out return",
            ),
          );
          const input = upload(
            transfer,
            "modelReturns",
            "Every JSON file in return",
            true,
          );
          transfer.append(
            submit(
              "Verify and evaluate return",
              async () =>
                perform("model", "accept", { files: await collect(input) }),
              "acceptModel",
            ),
          );
          control(out, "transfer");
          return;
        }
        small(
          out,
          d.receipt.compared +
            " predictions rechecked · largest absolute difference " +
            fmt(d.receipt.max_absolute_difference, 9),
        );
      } else out.append(node("h2", "Additional sample · separate evaluation"));
      const a = d.audit;
      small(
        out,
        "Scores support human review only. A new population or cadence requires fresh calibration.",
        "caution",
      );
      const plate = block(out, "instrument"),
        selectors = block(plate);
      const taskNames = Object.keys(a.tasks).filter(
        (k) => Object.keys(a.tasks[k].methods).length,
      );
      const target = field(
        selectors,
        "modelTask",
        "Question",
        taskNames[0],
        taskNames,
      );
      const method = field(selectors, "modelArm", "Method", "", []),
        category = field(selectors, "modelClass", "Class", "", []);
      const body = block(plate, "");
      const change = () => {
        const q = a.tasks[target.value];
        method.replaceChildren();
        category.replaceChildren();
        for (const k of Object.keys(q.methods)) s.option(method, k, k);
        q.classes.forEach((v, i) => s.option(category, String(i), v));
        render();
      };
      function render() {
        body.replaceChildren();
        const result = a.tasks[target.value].methods[method.value],
          j = +category.value;
        const c = result.calibration,
          chosen = result.by_class[j],
          bins = c.bins[j];
        small(
          body,
          result.abstained +
            " abstentions · " +
            result.unavailable +
            " unavailable · " +
            c.n +
            " labelled measurements",
          "condition",
        );
        if (a.tasks[target.value].reason)
          small(body, a.tasks[target.value].reason, "caution");
        const frame = block(body, "");
        const detail = node("p", "", "condition");
        const slider = track(
          body,
          "Predicted probability bin",
          bins.length,
          "modelBin",
          0,
          (i) => paint(i),
        );
        body.append(detail);
        function paint(i) {
          slider.value = i;
          frame.replaceChildren();
          const g = draw(
            frame,
            "Observed frequency and support per predicted bin. Diagonal indicates equality.",
            352,
          );
          const x = scale([0, 1], 86, 774),
            y = scale([0, 1], 230, 32);
          g.box(x(i / 10), 24, 68.8, 280, "trialBand");
          for (const n of [0, 0.5, 1]) {
            g.line(x(0), y(n), x(1), y(n));
            g.text(70, y(n) + 5, fmt(n), "end");
          }
          g.text(86, 16, "Observed fraction");
          g.line(x(0), y(0), x(1), y(1), "contactMark");
          const maximum = Math.max(1, ...bins.map((v) => v.count));
          bins.forEach((v, k) => {
            const u = x((k + 0.5) / 10),
              h = (42 * v.count) / maximum;
            if (v.count) {
              const px = x(v.predicted);
              g.line(
                px,
                y(v.predicted),
                px,
                y(v.observed),
                k === i ? "marker" : "whisker",
              );
              g.dot(
                px,
                y(v.observed),
                k === i ? 7 : 4.2,
                k === i ? "rivalDot" : "datum",
              );
              g.box(u - 16, 295 - h, 32, h, "datum");
            } else g.text(u, 289, "∅", "middle");
            g.text(u, 317, fmt((k + 0.5) / 10, 2), "middle");
          });
          g.text(
            86,
            344,
            "Bin centre  ·  bars show count  ·  maximum " + maximum,
          );
          g.pick((u) =>
            paint(Math.max(0, Math.min(9, Math.floor((u - 86) / 68.8)))),
          );
          const v = bins[i];
          detail.textContent =
            fmt(i / 10) +
            "–" +
            fmt((i + 1) / 10) +
            "  ·  " +
            (v.count
              ? v.hits +
                " / " +
                v.count +
                " from " +
                v.groups +
                " groups · mean score " +
                fmt(v.predicted) +
                " · observed " +
                fmt(v.observed)
              : "No labelled signals · frequency unavailable");
        }
        paint(0);
        facts(body, [
          [
            "Brier · raw → calibrated → adjusted",
            [c.brier.raw, c.brier.calibrated, c.brier.p]
              .map((x) => fmt(x, 5))
              .join(" → "),
          ],
          ["Precision", fmt(chosen.precision)],
          ["Recall", fmt(chosen.recall)],
          [
            "Reviewed positives",
            chosen.review.hits +
              " / " +
              chosen.review.known +
              " known in budget",
          ],
        ]);
        small(
          body,
          "The dashed line marks equality. The stems show departures from it. Empty bins have no measured frequency.",
        );
        const inspect = more(body, "Trace a prediction to its signal");
        const items = result.predictions;
        const choose = field(
          inspect,
          "individualSignal",
          "Signal and decision",
          "0",
          menu(items, (v) => a.records[v.index].id + " · " + v.decision),
        );
        const evidence = block(inspect, "");
        const update = () => {
          const v = items[+choose.value],
            row = a.records[v.index];
          evidence.replaceChildren();
          small(
            evidence,
            row.target +
              " · " +
              v.segment +
              " · " +
              v.decision +
              " · reference " +
              (v.truth || "unknown"),
            "condition",
          );
          if (v.p)
            table(
              evidence,
              "Stages of the prediction",
              ["Class", "Raw", "Calibrated", "Adjusted"],
              a.tasks[target.value].classes.map((k, i) => [
                k,
                fmt(v.raw[i], 5),
                fmt(v.calibrated[i], 5),
                fmt(v.p[i], 5),
              ]),
            );
          else
            small(
              evidence,
              "Required features or independent training support unavailable.",
              "caution",
            );
          small(
            evidence,
            "Decision floor " +
              fmt(a.threshold, 4) +
              " · review capacity " +
              a.capacity +
              ". No score changes a disposition.",
          );
        };
        choose.onchange = update;
        update();
      }
      target.onchange = change;
      method.onchange = category.onchange = render;
      change();
      detailed(out, "classify", a);
      const add = more(out, "Apply this frozen model to another sample");
      const file = upload(add, "extraSignals", "New signals · JSON");
      add.append(
        group(
          submit(
            "Score separate sample",
            async () =>
              perform("model", "score", { file: await read(file.files[0]) }),
            "scoreModel",
          ),
          submit(
            "Save checked model",
            () => download("model-file", {}, meta),
            "saveModel",
          ),
        ),
      );
      small(
        add,
        "Extra scores are temporary. Open saved to recover the original held-out audit.",
      );
      control(out, "replay");
    },
  );
  page(
    "replay",
    (host) => {
      host.append(
        submit(
          "Freeze simulated replay",
          () => start("replay"),
          "replayDemo",
          true,
        ),
      );
      const own = more(host, "Freeze a dated snapshot");
      const snap = upload(own, "snapFile", "Snapshot · JSON"),
        catalog = s.file(
          own,
          "snapCatalog",
          "Catalogue named in snapshot",
          ".csv,.json",
        );
      own.append(
        submit(
          "Freeze predictions",
          async () =>
            start("replay", {
              snapshot: await read(snap.files[0]),
              catalogue: await read(catalog.files[0]),
            }),
          "ownReplay",
        ),
      );
    },
    (out, d, meta) => {
      const w = d.study,
        r = w.record;
      out.append(node("h2", "The decision at " + r.cutoff));
      small(
        out,
        r.task + " · " + r.catalogue.release + " · " + r.catalogue.kind,
        "condition",
      );
      small(
        out,
        "Retrospective only · IMP07. Two historical TESS reductions agreed with modern proxies on 6/13 and 7/14 answered cases. Neither supplies prospective validation.",
        "caution",
      );
      if (r.catalogue.gaps.length) small(out, r.catalogue.gaps.join(" · "));
      const rail = block(out, "studyPhases");
      for (const [title, v] of [
        ["Catalogue", r.catalogue.available],
        ["Frozen cut", r.cutoff],
        ["Outcomes", w.answers?.as_of || "Sealed"],
      ]) {
        const x = block(rail, "");
        x.append(node("span", title), node("strong", v));
      }
      const plate = block(out, "instrument");
      const index = Math.max(
        0,
        r.cases.findIndex((x) => x.disagreement),
      );
      const pick = field(
        plate,
        "replayCase",
        "Predictions",
        String(index),
        menu(
          r.cases,
          (v) =>
            v.id +
            (v.decision == null
              ? " · abstain"
              : v.disagreement
                ? " · disagreement"
                : ""),
        ),
      );
      const body = block(plate, "");
      function render() {
        const c = r.cases[+pick.value],
          scores = Object.entries(c.scores);
        body.replaceChildren();
        small(
          body,
          c.target +
            " · " +
            (c.decision == null
              ? "Abstain"
              : c.decision
                ? "Positive decision"
                : "Negative decision") +
            " · " +
            (c.support.reason || c.domain.magnitude),
          "condition",
        );
        if (scores.length) {
          const g = draw(
            body,
            "Retrospective scores on a scale of zero to one",
            scores.length * 30 + 68,
          );
          g.line(485, 26, 485, scores.length * 30 + 35, "contactMark");
          g.text(160, 16, "0");
          g.text(485, 16, "0.5", "middle");
          g.text(810, 16, "1", "end");
          scores.forEach(([key, v], i) => {
            const y = i * 30 + 43;
            g.line(160, y, 810, y);
            g.text(8, y + 5, key + "  " + fmt(v, 3));
            g.dot(160 + 650 * v, y, 5);
          });
          small(
            body,
            "The vertical mark is the 0.5 decision boundary. Calibration may differ by model.",
          );
        }
        const near = Object.entries(c.support.neighbors || {}).filter(
          ([, v]) => v,
        );
        if (near.length)
          table(
            body,
            "Eligible neighbours",
            ["Reference", "ID", "Available by", "Distance"],
            near.map(([k, v]) => [k, v.id, v.available, fmt(v.distance)]),
          );
        const factors = Object.entries(c.support.contributions || {}).sort(
          (a, b) => b[1] - a[1],
        );
        if (factors.length)
          table(
            more(body, "Inspect unfamiliar measurements"),
            "Distance contributions",
            ["Feature", "Contribution"],
            factors.map(([k, v]) => [k.replaceAll("_", " "), fmt(v, 5)]),
          );
        const ans = w.answers?.by_id[c.id];
        if (w.answers)
          small(
            body,
            ans
              ? ans.available + " · " + ans.basis + " · " + ans.label
              : "No later outcome supplied",
            "caution",
          );
      }
      pick.onchange = render;
      render();
      if (d.verified)
        small(out, "Frozen inputs and predictions reproduced.", "condition");
      if (!w.answers) {
        const access = more(out, "Open a separate outcome record");
        const input = meta.example
          ? null
          : upload(access, "answerFile", "Later outcomes · JSON");
        small(
          access,
          "Opening records the later evidence here. Retain the original prediction for comparison.",
        );
        access.append(
          submit(
            "Recheck and reveal",
            async () =>
              perform(
                "replay",
                "reveal",
                input ? { file: await read(input.files[0]) } : {},
              ),
            "replayReveal",
          ),
        );
      } else {
        const series = [];
        for (const [kind, report] of Object.entries(w.analysis)) {
          for (const row of [
            report.pooled,
            ...report.groups.filter((g) => g.level === "faint"),
          ]) {
            for (const [k, v] of Object.entries(row.sources || {}))
              series.push([
                kind,
                row.level || "all",
                k,
                v.n,
                v.added.fixes,
                v.added.harms,
                fmt(v.added.gain),
              ]);
          }
        }
        table(
          out,
          "Added evidence versus fixed tree",
          ["Basis", "Group", "Source", "Paired", "Fixed", "Harmed", "Gain"],
          series,
        );
      }
      out.append(
        group(
          submit(
            "Verify frozen run",
            () => perform("replay", "verify"),
            "replayVerify",
          ),
          submit(
            "Save original predictions",
            () => download("frozen", {}, meta),
            "saveFrozen",
          ),
        ),
      );
      detailed(out, "replay", w);
      control(out, "queue");
    },
  );
}
