// Every visible bin keeps its measured counts. No interpolation across holes.
function sensitivityStudy(s) {
  const {
    setup,
    sourceFiles,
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
    warning,
    track,
    shorten,
  } = s;
  const key = "recovery";
  setup(
    key,
    ["sensitivity", "predictions", "grade"],
    (page) => {
      page.append(
        group(
          submit(
            "Map simulated field",
            () => perform(key, "sensitivity", { example: true }),
            "mapRecovery",
            true,
          ),
          button("Controlled trials", () => route("trials")),
        ),
      );
      sourceFiles(
        key,
        "sensitivity",
        "Run a pixel recovery study",
        "Select a recovery plan, the referenced pixel study and FITS files.",
      );
      const scoring = more(page, "Score predictions against a separate key");
      const pred = file(
        scoring,
        "blindPredictions",
        "Predictions only · JSON",
        ".json",
      );
      scoring.append(
        group(
          submit(
            "Freeze predictions",
            async () =>
              perform(key, "lock", { file: await read(pred.files[0]) }),
            "lockPredictions",
          ),
          submit(
            "Use simulated predictions",
            () => perform(key, "lock", { example: true }),
            "samplePredictions",
          ),
        ),
      );
    },
    (out, item) => {
      const d = item.result;
      if (d.prior_scores)
        out.append(
          node(
            "p",
            "Earlier evaluation for this study · " +
              d.prior_scores +
              ". This is repeat evidence.",
            "caution",
          ),
        );
      if (item.kind === "predictions") {
        out.append(
          node("h2", "Predictions frozen"),
          node(
            "p",
            d.study +
              " · " +
              d.method +
              " · " +
              d.count +
              " cases · " +
              shorten(d.sha256),
          ),
        );
        const answer = d.example
          ? null
          : file(out, "scoreAnswers", "Matching answers · JSON", ".json");
        out.append(
          node(
            "p",
            "Only open the key after evaluation choices are fixed. Results remain accessible here.",
            "keyline",
          ),
          submit(
            "Score predictions",
            async () =>
              perform(key, "grade", {
                parent: item.id,
                ...(answer ? { file: await read(answer.files[0]) } : {}),
              }),
            "gradePredictions",
            true,
          ),
        );
        report(out, item, "predictions", null);
        return;
      }
      if (item.kind === "grade") {
        const c = d.overall;
        out.append(
          node(
            "h2",
            (c.counts.exact || 0) +
              " of " +
              c.eligible +
              " signals matched exactly",
          ),
          node(
            "p",
            d.method +
              " · " +
              d.study +
              " · interval target " +
              fmt(100 * d.level, 2) +
              "%",
          ),
        );
        table(
          out,
          "Matching by noise and geometry",
          [
            "Noise",
            "Geometry",
            "Eligible",
            "Exact",
            "Harmonic",
            "Missed",
            "Uncertain",
          ],
          d.strata.map((v) => [
            v.noise,
            v.geometry,
            v.eligible,
            ...["exact", "harmonic", "missed", "uncertain"].map(
              (k) => v.counts[k] ?? 0,
            ),
          ]),
        );
        table(
          out,
          "Intervals and missing estimates",
          [
            "Parameter",
            "Covered / measured",
            "Unmeasured",
            "Covered / truth",
            "Bias",
            "Mean absolute error",
          ],
          Object.entries(c.parameters).map(([k, q]) => [
            k,
            q.covered + " / " + q.measured,
            q.unmeasured,
            q.covered + " / " + q.truth,
            fmt(q.bias, 6),
            fmt(q.mae, 6),
          ]),
        );
        const rows = more(out, "Assignment and ambiguity");
        table(
          rows,
          "Assignments",
          ["Case", "Signal", "Status", "Alert", "Possible matches"],
          d.cases.flatMap((v) =>
            v.signals.map((a) => [
              v.id,
              a.signal,
              a.status,
              a.alert,
              a.candidates.map((p) => p.alert + " · " + p.kind).join(", "),
            ]),
          ),
        );
        out.append(
          node(
            "p",
            "Intervals can look better when missed signals are omitted. Compare both denominators. " +
              warning,
            "caution",
          ),
        );
        report(out, item, "reliability", d);
        return;
      }
      out.append(
        node("h2", "Which events survived?"),
        node(
          "p",
          d.draws +
            " injections · threshold " +
            d.grid.threshold +
            " · review capacity " +
            d.grid.capacity +
            " · seed " +
            d.seed,
          "condition",
        ),
      );
      const plate = block(out, "instrument");
      const options = block(plate);
      const star = field(
        options,
        "plantStar",
        "Host and impact",
        "0",
        indices(d.slices, (v) => v.star + " · b " + fmt(v.impact)),
      );
      const count = field(options, "plantCount", "Count", "total", [
        ["total", "Reviewed / planted"],
        ["detection", "Detected / planted"],
        ["eligible", "Reviewed / eligible"],
      ]);
      const area = block(plate, "surfaceScroll"),
        legend = node("p", null, "keyline");
      plate.append(legend);
      const inspect = block(out, "studyDetail");
      let x = 0,
        y = 0,
        selected = 0;
      const ordered = (v) => [...new Set(v)].sort((a, b) => a - b);
      function rebuild() {
        const layer = d.slices[+star.value];
        const periods = ordered(layer.cells.map((c) => c.period)),
          sizes = ordered(layer.cells.map((c) => c.radius));
        const cells = new Map(
          layer.cells.map((c) => [c.period + "/" + c.radius, c]),
        );
        area.replaceChildren();
        const matrix = block(area, "recoveryGrid");
        matrix.style.setProperty("--periods", periods.length);
        matrix.append(node("span", "k  /  days", "cornerAxis"));
        for (const a of periods)
          matrix.append(node("span", String(a), "periodAxis"));
        const buttons = [];
        area.scrollLeft = 0;
        area.scrollTop = 0;
        for (const [j, k] of sizes.entries()) {
          matrix.append(node("span", String(k), "radiusAxis"));
          for (const [i, p] of periods.entries()) {
            const q = cells.get(p + "/" + k)?.[count.value];
            const label = (q?.hits ?? 0) + " / " + (q?.total ?? 0);
            const btn = button(label, () => {
              selected = 0;
              show(i, j);
            });
            btn.dataset.tested = q?.total
              ? q.rate == null
                ? "few"
                : "yes"
              : "no";
            btn.setAttribute(
              "aria-label",
              p +
                " days, radius ratio " +
                k +
                ", " +
                label +
                (q?.total ? "" : " untested"),
            );
            btn.style.setProperty(
              "--amount",
              Math.round(100 * (q?.rate || 0)) + "%",
            );
            btn.onkeydown = (e) => {
              const shift = {
                ArrowLeft: [-1, 0],
                ArrowRight: [1, 0],
                ArrowUp: [0, -1],
                ArrowDown: [0, 1],
              }[e.key];
              if (!shift) return;
              e.preventDefault();
              selected = 0;
              show(
                Math.max(0, Math.min(periods.length - 1, i + shift[0])),
                Math.max(0, Math.min(sizes.length - 1, j + shift[1])),
              );
              buttons[y * periods.length + x].focus();
              buttons[y * periods.length + x].scrollIntoView({
                block: "nearest",
                inline: "nearest",
              });
            };
            matrix.append(btn);
            buttons.push(btn);
          }
        }
        legend.textContent =
          "Radius ratio k by period in days. Fill length shows fraction. Hatching marks zero trials. Dots mark fewer than " +
          d.minimum +
          " draws. Use arrows to follow adjacent cells.";
        function show(i, j) {
          x = i;
          y = j;
          buttons.forEach((btn, n) => {
            const here = n === y * periods.length + x;
            btn.tabIndex = here ? 0 : -1;
            btn.setAttribute("aria-pressed", String(here));
          });
          const cell = cells.get(periods[i] + "/" + sizes[j]),
            rate = cell?.[count.value];
          inspect.replaceChildren(
            node("h3", periods[i] + " days · k " + sizes[j]),
            node(
              "p",
              (rate?.hits ?? 0) +
                " / " +
                (rate?.total ?? 0) +
                " · " +
                (rate?.rate == null
                  ? "Rate withheld"
                  : fmt(rate.rate * 100, 2) +
                    "% · 95% Wilson " +
                    rate.interval
                      .map((a) => fmt(a * 100, 2) + "%")
                      .join(" to ")),
              "condition",
            ),
          );
          if (!cell) {
            inspect.append(
              node(
                "p",
                "Untested coordinate. There is no measurement of sensitivity here.",
                "caution",
              ),
            );
            return;
          }
          if (!rate.total)
            inspect.append(
              node(
                "p",
                "No eligible trials. The planted events remain in the trace.",
                "caution",
              ),
            );
          const entries = [...cell.draws].sort((a, b) => a.phase - b.phase);
          const strip = block(inspect, "phaseStrip");
          const markers = entries.map((a, n) => {
            const pick = button("", () => move(n));
            pick.setAttribute(
              "aria-label",
              "Inspect " + a.id + " at phase " + fmt(a.phase, 5),
            );
            pick.dataset.kept = String(a.stop === "recovered");
            strip.append(pick);
            return pick;
          });
          const line = track(
            inspect,
            "Injection by increasing phase",
            entries.length,
            "phaseCursor",
            0,
            move,
          );
          const detail = block(inspect, "");
          function move(n) {
            selected = n;
            line.value = n;
            const v = entries[n];
            line.setAttribute("aria-valuetext", v.id + " · " + fmt(v.phase, 5));
            markers.forEach((p, j) =>
              p.setAttribute("aria-pressed", String(j === n)),
            );
            detail.replaceChildren(
              node(
                "p",
                "Trial " +
                  v.id +
                  " · phase " +
                  fmt(v.phase, 6) +
                  " · " +
                  (v.stop === "recovered"
                    ? "Recovered"
                    : "First loss · " + v.stop),
                "condition",
              ),
              node("p", v.reason, "caution"),
            );
            const steps = block(detail, "trialFlow");
            for (const q of cell.flow) {
              const row = block(steps, "flowRow");
              row.dataset.failed = String(q.stage === v.stop);
              const bar = node("span", null, "flowLine");
              bar.style.setProperty(
                "--amount",
                (q.passed * 100) / cell.draws.length + "%",
              );
              row.append(
                node("span", q.stage),
                bar,
                node("span", q.lost + " lost / " + q.entered),
              );
            }
            if (v.peaks)
              table(
                detail,
                "Selected injection",
                ["Stage", "Period · d", "Score", "Clock match", "Decision"],
                ["raw", "clean"].map((k) => {
                  const p = v.peaks[k];
                  return [
                    k,
                    fmt(p.period, 6),
                    fmt(p.score, 3),
                    p.match,
                    p.decision,
                  ];
                }),
              );
            detail.append(
              node(
                "p",
                "Cells retain every planted trial. Stage counts cover the cell. The marked step belongs to this draw. Half and double periods are aliases. A tie across the review cut is withheld.",
                "keyline",
              ),
            );
            if (v.rank)
              detail.append(
                node(
                  "p",
                  "Rank range " +
                    v.rank.join("–") +
                    " · review cap " +
                    d.grid.capacity,
                ),
              );
            if (v.support)
              detail.append(
                node(
                  "p",
                  (v.support.samples ?? 0) +
                    " sampled exposures · " +
                    (v.support.cycles?.length ?? 0) +
                    " cycles · aperture loss " +
                    fmt(v.aperture_ppm, 3) +
                    " ppm",
                ),
              );
            const matches = layer.cells.flatMap((c) =>
              c.draws
                .filter((a) => a.stop === "recovered")
                .map((a) => ({ c, a })),
            );
            if (matches.length && v.stop !== "recovered") {
              const near = matches.sort((a, b) => {
                const cost = ({ c, a }) =>
                  Number(c.period !== cell.period) +
                  Number(c.radius !== cell.radius) +
                  Math.min(
                    Math.abs(a.phase - v.phase),
                    1 - Math.abs(a.phase - v.phase),
                  );
                return cost(a) - cost(b);
              })[0];
              detail.append(
                button("Find a recovery on this star", () => {
                  selected = [...near.c.draws]
                    .sort((a, b) => a.phase - b.phase)
                    .indexOf(near.a);
                  show(
                    periods.indexOf(near.c.period),
                    sizes.indexOf(near.c.radius),
                  );
                  lineFocus();
                }),
              );
            }
          }
          function lineFocus() {
            document.getElementById("phaseCursor")?.focus();
          }
          move(Math.min(selected, entries.length - 1));
        }
        show(x, y);
      }
      star.onchange = () => {
        x = 0;
        y = 0;
        selected = 0;
        rebuild();
      };
      count.onchange = rebuild;
      rebuild();
      if (d.survey) {
        const alerts = more(out, "Survey alerts · independent controls");
        alerts.append(
          node(
            "p",
            d.survey.source +
              " · " +
              d.survey.replicas.length +
              " replicas. A separate control cannot calibrate this pixel field.",
          ),
        );
        table(
          alerts,
          "Expected alerts",
          ["Regime", "Threshold", "Mean raw", "Mean unique", "Any alert"],
          d.survey.groups.flatMap((q) =>
            q.estimates.map((e) => [
              q.regime ?? "All",
              e.threshold,
              fmt(e.raw.mean),
              fmt(e.unique.mean),
              e.unique.any_alert.hits + " / " + e.unique.any_alert.total,
            ]),
          ),
        );
      }
      out.append(
        node("p", warning, "caution"),
        group(
          button("Population inference →", () => route("population")),
          button("Check alarms", () => route("uncertainty")),
        ),
      );
      report(out, item, "recovery", d);
    },
  );
}

function populationStudy(s) {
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
    interval,
    draw,
    scale,
    track,
  } = s;
  const key = "population";
  setup(
    key,
    ["survey"],
    (page) => {
      page.append(
        group(
          submit(
            "Survey two populations",
            () => perform(key, "survey", { example: true }),
            "surveyDemo",
            true,
          ),
          submit(
            "Remove calibration",
            () => perform(key, "survey", { example: true, stress: true }),
            "surveyStress",
          ),
        ),
      );
      const source = more(page, "Run a population study");
      source.append(
        node(
          "p",
          "Select a population/1 study with searched and eligible stars, joint recovery, reliability and possible hosts. Include stars with no alerts.",
        ),
      );
      const spec = file(source, "planSurvey", "Survey · JSON", ".json");
      source.append(
        submit(
          "Analyse survey",
          async () =>
            perform(key, "survey", { file: await read(spec.files[0]) }),
          "surveyFile",
        ),
      );
    },
    (out, item) => {
      const d = item.result,
        p = d.plan,
        pe = p.period_days,
        r = p.radius_earth,
        n = r.length - 1;
      out.append(
        node("h2", p.title),
        node(
          "p",
          p.kind +
            " · " +
            p.candidates.length +
            " candidates · " +
            p.draws +
            " draws · out of grid " +
            interval(d.allocation.outside),
          "condition",
        ),
      );
      const art = block(out, "instrument"),
        fields = block(art);
      const groupPick = field(
        fields,
        "starClass",
        "Stellar sample",
        "0",
        indices(p.groups, (v) => v.name),
      );
      const slice = field(
        fields,
        "periodClass",
        "Period range",
        "0",
        indices(pe.slice(0, -1), (a, i) => a + "–" + pe[i + 1] + " days"),
      );
      const selected = field(
        art,
        "sizeClass",
        "Radius range",
        String(p.gap_index),
        indices(
          r.slice(0, -1),
          (a, i) =>
            fmt(a, 6) +
            "–" +
            fmt(r[i + 1], 6) +
            " R⊕" +
            (p.gap_index === i ? " · preset contrast" : ""),
        ),
      );
      const picture = block(art, ""),
        details = block(out, "studyDetail");
      function display() {
        picture.replaceChildren();
        details.replaceChildren();
        const h = +groupPick.value,
          i = +slice.value,
          j = +selected.value,
          group = p.groups[h],
          data = d.strata[h],
          index = i * n + j;
        const cells = data.cells.slice(i * n, i * n + n),
          cell = cells[j],
          rep = group.recovery[index];
        const graph = draw(
          picture,
          "Aligned size bins. Top shows allocated detections, below are rates per hundred stars. Crosses indicate absent support.",
          355,
        );
        const width = 718 / n,
          x = (k) => 68 + width * (k + 0.5);
        const a = scale(
          [0, Math.max(1, ...cells.flatMap((c) => [c.primary, c.assigned[2]]))],
          141,
          35,
        );
        const b = scale(
          [
            0,
            Math.max(0.01, ...cells.map((c) => (c.rate ? c.rate[2] * 100 : 0))),
          ],
          289,
          181,
        );
        graph.box(x(j) - width * 0.48, 24, width * 0.96, 273, "activeColumn");
        for (const [y, title] of [
          [20, "Weighted and allocated detections"],
          [169, "Estimated planets per 100 stars"],
        ]) {
          graph.text(16, y, title);
        }
        graph.line(68, 141, 786, 141);
        graph.line(68, 289, 786, 289);
        graph.text(
          61,
          40,
          fmt(
            Math.max(1, ...cells.flatMap((c) => [c.primary, c.assigned[2]])),
            1,
          ),
          "end",
        );
        graph.text(
          61,
          186,
          fmt(
            Math.max(0.01, ...cells.map((c) => (c.rate ? c.rate[2] * 100 : 0))),
            2,
          ),
          "end",
        );
        graph.text(61, 144, "0", "end");
        graph.text(61, 292, "0", "end");
        for (const [k, v] of cells.entries()) {
          const u = x(k);
          graph.box(
            u - width * 0.27,
            a(v.primary),
            width * 0.54,
            141 - a(v.primary),
            "primaryCount",
          );
          for (const [values, y, q] of [
            [v.assigned, a, 1],
            [v.rate, b, 100],
          ]) {
            if (!values) {
              graph.line(u - 6, 231, u + 6, 243, "whisker");
              graph.line(u - 6, 243, u + 6, 231, "whisker");
              continue;
            }
            graph.line(u, y(values[0] * q), u, y(values[2] * q), "whisker");
            graph.dot(
              u,
              y(values[1] * q),
              k === j ? 6 : 4,
              k === j ? "anchor" : "datum",
            );
          }
          graph.text(u, 317, fmt(r[k], 3), "middle");
        }
        graph.text(427, 347, "Lower radius edge · Earth radii", "middle");
        graph.pick((u) => {
          selected.value = String(
            Math.min(n - 1, Math.max(0, Math.floor((u - 68) / width))),
          );
          display();
        });
        picture.append(
          node(
            "p",
            "Bars assume the first host and weight by reliability. Points and 95% intervals include uncertain host and radius. Crosses withhold rates. Choose a column for the underlying counts.",
            "keyline",
          ),
        );
        const combined = d.population.cells[index];
        details.append(
          node(
            "h3",
            fmt(r[j], 5) + "–" + fmt(r[j + 1], 5) + " R⊕ · " + group.name,
          ),
          node(
            "p",
            cell.rate
              ? interval(cell.rate, 100) + " planets per 100 stars"
              : "Rate withheld · " + cell.reason,
            cell.rate ? "condition" : "caution",
          ),
        );
        s.facts(details, [
          [
            "Stars searched",
            group.searched + " of " + group.eligible + " eligible",
          ],
          ["Recovery", rep ? rep.join(" / ") : "No injections"],
          ["Geometric probability", interval(cell.geometry)],
          ["Effective stars", interval(cell.effective_stars, 1, 1)],
          [
            "All groups per 100 stars",
            combined.rate
              ? interval(combined.rate, 100)
              : "Withheld · " + combined.reason,
          ],
        ]);
        const records = p.candidates.filter(
          (c) =>
            pe[i] <= c.period_days &&
            c.period_days < pe[i + 1] &&
            c.hosts.some(
              (v) =>
                v.group === group.name &&
                v.radius_earth >= r[j] &&
                v.radius_earth < r[j + 1],
            ),
        );
        const raw = more(
          details,
          "Inspect " +
            records.length +
            " candidates with a nominal host in this bin",
        );
        raw.append(
          node(
            "p",
            "Individual nominal radii do not track probabilistic migration across bins. Intervals are conditional on the supplied selection and calibration.",
          ),
        );
        function page(offset) {
          const view = block(raw, "");
          const draw = () => {
            view.replaceChildren();
            table(
              view,
              "Candidate support",
              [
                "Candidate",
                "Period · d",
                "Reliability",
                "Alternative radii · R⊕",
              ],
              records
                .slice(offset, offset + 50)
                .map((c) => [
                  c.id,
                  fmt(c.period_days, 6),
                  fmt(c.reliability, 5),
                  c.hosts
                    .map(
                      (h) =>
                        h.group +
                        " " +
                        fmt(h.radius_earth, 5) +
                        " (" +
                        fmt(100 * h.probability, 2) +
                        "%)",
                    )
                    .join(" · "),
                ]),
            );
            if (offset > 0)
              view.append(
                button("Previous 50", () => {
                  offset -= 50;
                  draw();
                }),
              );
            if (offset + 50 < records.length)
              view.append(
                button("Next 50", () => {
                  offset += 50;
                  draw();
                }),
              );
          };
          draw();
        }
        page(0);
        details.append(node("h3", "How size estimates migrate"));
        table(
          details,
          "Bin migration",
          [
            "Primary host",
            "Host mixture",
            "Mean after scatter",
            "Median [95%]",
          ],
          [
            [
              fmt(cell.primary),
              fmt(cell.hosts),
              fmt(cell.mean_count),
              interval(cell.assigned),
            ],
          ],
        );
        const model = data.controls[i];
        const profile = data.profiles[i];
        const header =
          "Preset radius test · " +
          fmt(r[p.gap_index], 4) +
          "–" +
          fmt(r[p.gap_index + 1], 4) +
          " R⊕";
        const audit = more(details, header);
        audit.append(
          node(
            "p",
            "Density contrast " +
              interval(profile.contrast) +
              ". The forward test starts flat per log radius and keeps the tested bin fixed as you inspect other columns.",
          ),
        );
        if (model.stages)
          table(
            audit,
            "Conditional selection experiment",
            ["Step", "Contrast [95%]", "Finite tail", "Draws"],
            model.stages.map((x) => [
              x.name,
              interval(x.contrast),
              fmt(x.fraction, 5),
              x.used,
            ]),
          );
        else audit.append(node("p", model.reason, "caution"));
      }
      for (const select of [groupPick, slice, selected])
        select.onchange = display;
      display();
      if (d.forecast) {
        const q = d.forecast,
          options = p.forecast.extensions;
        const seasons = more(out, "Compare seasons on one simulated cohort");
        seasons.append(
          node(
            "p",
            "Current detections " +
              interval(q.current) +
              " · same realizations in each extension. Gains describe the forecast cohort only.",
          ),
        );
        table(
          seasons,
          "Paired season gains",
          ["Extension", "Total [95%]", "Gain [95%]", "Average gain"],
          q.extensions.map((x, j) => [
            options[j].name,
            interval(x.total),
            interval(x.gain),
            fmt(x.mean_gain),
          ]),
        );
        const note = block(seasons, "nativeReading");
        const step = track(
          seasons,
          "Paired realization",
          q.paired_counts.length,
          "seasonDraw",
          0,
          move,
        );
        function move(i) {
          const [transiting, initial, ...gains] = q.paired_counts[i];
          note.textContent =
            "Draw " +
            (i + 1) +
            " · " +
            transiting +
            " transiting · " +
            initial +
            " current · " +
            options.map((v, k) => v.name + " +" + gains[k]).join(" / ");
          step.setAttribute("aria-valuetext", note.textContent);
        }
        move(0);
      }
      out.append(
        group(
          button("Sensitivity and misses", () => route("recovery")),
          button("Archive and sample", () => route("inventory")),
        ),
      );
      report(out, item, "population", d);
    },
  );
}
