function campaignDesk(s) {
  const {
    page,
    control,
    submit,
    start,
    perform,
    request,
    block,
    more,
    group,
    field,
    fmt,
    facts,
    small,
    table,
    menu,
    upload,
    read,
    download,
    draw,
    track,
    scale,
    span,
    selected,
    decimal,
  } = s;
  const drafts = new Map();
  function warnUnsaved(event) {
    event.preventDefault();
    event.returnValue = true;
  }
  function keepDraft(key, change) {
    if (change) drafts.set(key, change);
    else drafts.delete(key);
    if (drafts.size) window.addEventListener("beforeunload", warnUnsaved);
    else window.removeEventListener("beforeunload", warnUnsaved);
  }
  const cases = (d) => d.report.rows.filter((x) => x.arm);
  function positions(host, d, meta, key, update) {
    const rows = cases(d),
      active = Math.max(
        0,
        rows.findIndex((x) => x.id === selected[meta.id]),
      );
    const room = block(host, "instrument");
    const pick = field(
      room,
      key + "Select",
      "Assigned case",
      String(active),
      menu(
        rows,
        (q, i) =>
          i +
          1 +
          " · " +
          q.id +
          " / " +
          (q.arm === "random" ? "audit" : "targeted") +
          " / " +
          q.returned +
          " of 2 returned",
      ),
    );
    const slots = [];
    for (const [arm, title] of [
      ["random", "Audit reserve"],
      ["targeted", "Targeted review"],
    ]) {
      const bucket = rows.filter((q) => q.arm === arm),
        line = block(room, "roster");
      const mins = bucket.reduce((a, q) => a + q.request.minutes * 2, 0);
      small(
        line,
        title + " · " + bucket.length + " cases · " + mins + " min",
        "condition",
      );
      const strip = block(line, "tickets");
      for (const q of bucket) {
        const i = rows.indexOf(q);
        const ticket = button(String(i + 1), () => {
          pick.value = String(i);
          show();
        });
        ticket.setAttribute(
          "aria-label",
          title + " " + q.id + " · " + q.returned + " returns",
        );
        ticket.title = q.id + " · " + q.request.minutes * 2 + " min";
        ticket.dataset.received = q.returned;
        strip.append(ticket);
        slots[i] = ticket;
      }
    }
    small(
      room,
      "A mark below a case shows one return. A full line shows a pair. Positions stay fixed.",
    );
    const detail = block(host, "studyDetail");
    function show() {
      const i = +pick.value,
        q = rows[i];
      selected[meta.id] = q.id;
      detail.replaceChildren();
      slots.forEach((el, j) =>
        el.setAttribute("aria-pressed", String(i === j)),
      );
      detail.append(node("h3", q.id + " · " + q.regime));
      const a = d.reasons[q.id];
      const prof = a.profile,
        points = prof.loss_ppm;
      const paper = block(detail, "instrument");
      const g = draw(
        paper,
        "Folded loss in parts per million by profile bin",
        185,
      );
      const domain = span([
          0,
          ...points.flatMap((v) =>
            v == null ? [] : [v - prof.noise_ppm, v + prof.noise_ppm],
          ),
        ]),
        y = scale(domain, 35, 141),
        x = scale([0, 30], 90, 786);
      g.text(12, 17, "Loss · ppm");
      g.text(69, 40, fmt(domain[1], 0), "end");
      g.text(69, 145, fmt(domain[0], 0), "end");
      g.line(90, y(0), 786, y(0));
      for (const [j, v] of points.entries()) {
        if (v == null) {
          g.text(x(j), 90, "×", "middle");
          continue;
        }
        g.line(
          x(j),
          y(v - prof.noise_ppm),
          x(j),
          y(v + prof.noise_ppm),
          "whisker",
        );
        g.dot(x(j), y(v), 4);
      }
      for (const j of [0, 5, 10, 15, 20, 25, 30])
        g.text(x(j), 173, j, "middle");
      const mark = g.line(0, 24, 0, 150, "marker"),
        tip = node("p", "", "condition");
      const seek = track(
        paper,
        "Evidence bin",
        points.length,
        key + "Bin",
        15,
        cursor,
      );
      function cursor(j) {
        seek.value = j;
        mark.setAttribute("x1", x(j));
        mark.setAttribute("x2", x(j));
        tip.textContent =
          "Bin " +
          j +
          " · " +
          (points[j] == null
            ? "No measurement"
            : fmt(points[j], 2) + " ± " + fmt(prof.noise_ppm, 2) + " ppm") +
          " · " +
          fmt(prof.period_days, 6) +
          " d period";
      }
      g.pick((px) =>
        cursor(Math.min(30, Math.max(0, Math.round((px - 90) / 23.2)))),
      );
      paper.append(tip);
      cursor(15);
      update(detail, q, a, seek);
    }
    pick.onchange = show;
    show();
  }
  page(
    "queue",
    (host) => {
      const params = block(host);
      for (const [id, name, v] of [
        ["slots", "Case limit", 24],
        ["minutes", "Paired minutes", 300],
        ["reserved", "Random reserve", 8],
      ])
        field(params, id, name, v, "number");
      host.append(
        submit(
          "Preview simulated queue",
          () =>
            start("queue", {
              example: true,
              limit: decimal("slots"),
              minutes: decimal("minutes"),
              random: decimal("reserved"),
            }),
          "queueDemo",
          true,
        ),
      );
      const own = more(host, "Allocate from my release and plan");
      small(
        own,
        "Your plan supplies its own budget, aliases, seed and sharing permissions. Keep the analysis offline.",
      );
      const release = upload(own, "queueRelease", "Release · JSON"),
        plan = upload(own, "queuePlan", "Allocation plan · JSON");
      own.append(
        submit(
          "Preview plan",
          async () =>
            start("queue", {
              release: await read(release.files[0]),
              plan: await read(plan.files[0]),
            }),
          "queueFile",
        ),
      );
    },
    (out, d, meta) => {
      const r = d.report,
        p = r.plan,
        h = r.allocation;
      out.append(
        node("h2", d.frozen ? "Allocation fixed" : "Check the allocation"),
      );
      small(
        out,
        h.order.length +
          " / " +
          p.limit +
          " slots · " +
          h.minutes +
          " / " +
          p.minutes +
          " min · " +
          h.eligible +
          " eligible · seed " +
          p.seed,
        "condition",
      );
      if (!d.frozen) {
        small(
          out,
          "Each invitation has two readers. The random draw is reserved before ranking. To change the budget create a new preview.",
          "caution",
        );
        out.append(
          submit(
            "Freeze allocation",
            () => perform("queue", "freeze", { expect: r.campaign }),
            "freezeQueue",
            true,
          ),
        );
      } else control(out, "review", "Open paired returns →");
      for (const row of d.pending)
        small(
          out,
          row.name +
            " · " +
            row.ids.length +
            " new or changed records pending. The queue has not moved.",
          "caution",
        );
      for (const row of d.pending) {
        const changes = more(
          out,
          "Inspect pending records · " + row.source.slice(0, 12),
        );
        small(changes, "New or changed · " + (row.ids.join(", ") || "none"));
        small(
          changes,
          "Absent in the later file · " + (row.removed.join(", ") || "none"),
        );
      }
      positions(out, d, meta, "queue", (p, q, a) => {
        facts(p, [
          [
            "Route",
            q.arm === "random"
              ? "Probability sample · " +
                fmt(100 * h.random_fraction, 3) +
                "% inclusion"
              : "Targeted · rank " + q.rank,
          ],
          ["Paired cost", 2 * q.request.minutes + " min"],
          ["Ambiguity", fmt(a.ambiguity)],
          ["Model conflict", a.conflict ? "Yes" : "No"],
          ["Scarcity", fmt(a.scarcity)],
          ["Science value", q.request.value + " / 5"],
          ["Deadline", q.request.deadline || "None"],
          ["Access", q.request.access],
        ]);
        if (!d.frozen) return;
        const key = meta.id + "/" + q.id,
          old = d.notes[q.id];
        const note = field(
          p,
          "caseDraft",
          "Private coordinator draft",
          drafts.get(key)?.text ?? old?.note ?? "",
          "textarea",
        );
        note.maxLength = 2000;
        const status = node("p", null, "condition");
        status.setAttribute("role", "status");
        const saved = old?.note ?? "";
        const reset = button("Discard edit", () => {
          if (!confirm("Discard this edit and return to the last saved text?"))
            return;
          note.value = saved;
          keepDraft(key, null);
          describe();
          note.focus();
        });
        reset.id = "discardCaseEdit";
        function describe() {
          const pending = drafts.get(key);
          reset.hidden = !pending;
          status.textContent = !pending
            ? old
              ? "Saved revision " + old.revision
              : "No saved draft"
            : pending.revision === (old?.revision ?? 0)
              ? "Unsaved edit · Save before closing"
              : "Newer draft on disk · Copy your edit before discarding it";
        }
        note.oninput = () => {
          keepDraft(
            key,
            note.value === saved
              ? null
              : {
                  text: note.value,
                  revision: drafts.get(key)?.revision ?? old?.revision ?? 0,
                },
          );
          describe();
        };
        describe();
        p.append(status);
        p.append(
          submit(
            "Save private draft",
            async () => {
              const v = drafts.get(key) || {
                text: note.value,
                revision: old?.revision ?? 0,
              };
              const result = await perform(
                "queue",
                "draft",
                {
                  case: q.id,
                  note: v.text.trim().replace(/[\r\n]+/g, " "),
                  revision: v.revision,
                },
                meta.id,
                () => keepDraft(key, null),
              );
              return result + " · draft saved";
            },
            "saveCaseNote",
          ),
          reset,
        );
        small(
          p,
          "Private drafts stay on this computer and never enter reviewer packets.",
        );
      });
      if (d.frozen) {
        const later = more(out, "Park new evidence outside this queue");
        const file = meta.example
          ? null
          : upload(later, "nextQueueFile", "New release · JSON");
        later.append(
          submit(
            meta.example ? "Compare a changed sample" : "Check next release",
            async () =>
              perform(
                "queue",
                "pending",
                file ? { file: await read(file.files[0]) } : {},
              ),
            "parkArrival",
          ),
        );
      }
      const estimate = more(out, "Compare screening with a uniform search");
      const { workload: w, uniform: u, screening: b, novelty: n } = d.capacity;
      small(
        estimate,
        "Separate compute benchmark · fast gate " +
          b.gate +
          " · " +
          b.sampled +
          " random rejects checked. Keep all score ties together. This comparison does not assign readers.",
      );
      const inner = block(estimate, "instrument");
      const range = Math.max(1, Math.min(h.eligible, w.budget * 2));
      const result = block(inner, "");
      const recalc = (count) => {
        result.replaceChildren();
        small(
          result,
          count + " review slots · known positives only",
          "condition",
        );
        const rows = [w, u].map((run, i) => {
          const v = run.points.filter((q) => q.reviews <= count).at(-1);
          return [
            i ? "Uniform" : "Screened",
            v.reviews,
            fmt(v.cut),
            v.retained,
            v.missed,
            v.unknown_outside,
          ];
        });
        table(
          result,
          "Workload at capacity",
          ["Fit", "Used", "Cut", "Kept", "Missed", "Unknown outside"],
          rows,
        );
      };
      track(
        inner,
        "Hypothetical capacity",
        range + 1,
        "comparisonSlots",
        Math.min(range, w.budget),
        recalc,
      );
      recalc(Math.min(range, w.budget));
      if (n.clusters.length)
        table(
          estimate,
          "Detector coincidences",
          ["Detector", "Tick", "Related signals"],
          n.clusters.map((c) => [c.detector, c.tick, c.ids.join(", ")]),
        );
      small(
        estimate,
        "Unusual profiles for inspection · " +
          (n.ranked.slice(0, 10).join(", ") || "None"),
      );
      control(out, "monitor");
    },
  );
  page(
    "review",
    (host) => {
      small(
        host,
        "Coordinator workspace · distribute only the separate packet assigned to each reviewer. Use aliases and a private transfer. Each packet can save its own draft.",
      );
      control(host, "queue", "Prepare a review queue");
      const alternative = more(host, "Reanalyse an issued case independently");
      const copy = upload(alternative, "incomingCase", "Issued case · JSON");
      const controls = block(alternative);
      const name = field(controls, "analyst", "Analyst alias"),
        method = field(controls, "alternativeMethod", "Template", "flexible", [
          "central",
          "flexible",
        ]),
        mask = field(controls, "refitMask", "Exclude bins · comma separated"),
        bin = field(controls, "refitBin", "Evidence bin", 15, "number"),
        access = field(controls, "refitAccess", "Permission", "private", [
          "private",
          "team",
          "public",
        ]);
      const reason = field(
        alternative,
        "refitReason",
        "Reason for this analysis",
      );
      alternative.append(
        submit(
          "Compute and save refit",
          async () =>
            download("refit", {
              file: await read(copy.files[0]),
              author: name.value,
              method: method.value,
              mask: mask.value.trim() ? mask.value.split(",").map(Number) : [],
              reason: reason.value,
              bin: decimal(bin.id),
              access: access.value,
            }),
          "computeRefit",
        ),
      );
    },
    (out, d, meta) => {
      if (!d.frozen) {
        small(
          out,
          "Open the allocation in Survey triage and freeze it before issuing packets.",
          "caution",
        );
        return;
      }
      const r = d.report;
      out.append(node("h2", "Two independent readings"));
      small(
        out,
        r.agreement.n +
          " / " +
          r.allocation.order.length +
          " paired · " +
          r.agreement.same +
          " matched verdicts · κ " +
          fmt(r.agreement.kappa),
        "condition",
      );
      const reports = more(out, "Agreement and missing returns");
      table(
        reports,
        "Returns by allocation",
        ["Selection", "Pairs", "Agreement", "Neither", "Response fraction"],
        Object.entries(r.arms).map(([k, v]) => [
          k,
          v.agreement.n,
          fmt(v.agreement.observed),
          v.neither,
          fmt(v.response),
        ]),
      );
      small(
        reports,
        "Only pairs enter agreement. Non-response may be selective. The original judgements remain after adjudication.",
      );
      out.append(
        group(
          ...[0, 1].map((i) =>
            submit(
              "Save packet " + (i + 1),
              () => download("packet", { slot: i }, meta),
              "packet" + i,
            ),
          ),
        ),
      );
      const item = upload(out, "replyFile", "Final reviewer return · JSON");
      out.append(
        submit(
          "Record return",
          async () =>
            perform("review", "response", { file: await read(item.files[0]) }),
          "importReturn",
        ),
      );
      if (d.received)
        small(
          out,
          d.received.added +
            " recorded · " +
            d.received.duplicates +
            " already present",
          "condition",
        );
      positions(out, d, meta, "review", (p, q, a, seek) => {
        small(
          p,
          q.returned +
            " / 2 received · " +
            (q.pair
              ? q.disputed
                ? "Disagreement"
                : "Concordant"
              : "Judgements sealed. An absent return contributes no vote."),
          q.disputed ? "caution" : "condition",
        );
        if (meta.example)
          p.append(
            group(
              ...[0, 1].map((i) =>
                submit(
                  "Simulate return " + (i + 1),
                  () => perform("review", "sample", { case: q.id, slot: i }),
                  "sampleReturn" + i,
                ),
              ),
            ),
          );
        if (!q.pair) return;
        table(
          p,
          "Original answers and later contributions",
          ["Role", "Author", "Verdict or fit", "Bin", "Reason", "Sharing"],
          [...q.pair, ...q.history].map((v) => [
            v.kind,
            v.author,
            v.body.verdict || v.body.method,
            v.body.bin,
            v.body.reason,
            v.body.access,
          ]),
        );
        const settle = more(p, "Record an independent adjudication");
        const who = field(settle, "judge", "Designated alias"),
          verdict = field(settle, "refDecision", "Decision", "uncertain", [
            "uncertain",
            "candidate",
            "reject",
          ]),
          confidence = field(settle, "confidence", "Confidence", "low", [
            "low",
            "medium",
            "high",
          ]),
          access = field(settle, "resolutionAccess", "Permission", "private", [
            "private",
            "team",
            "public",
          ]),
          why = field(settle, "resolveNote", "Reason at the selected bin");
        settle.append(
          submit(
            "Record adjudication",
            () =>
              perform("review", "resolve", {
                case: q.id,
                author: who.value,
                decision: {
                  verdict: verdict.value,
                  confidence: confidence.value,
                  access: access.value,
                  bin: +seek.value,
                  reason: why.value,
                },
              }),
            "resolveCase",
          ),
        );
        const file = upload(
          p,
          "returnFit",
          "Returned independent refit · JSON",
        );
        p.append(
          submit(
            "Reproduce and attach",
            async () =>
              perform("review", "attach", {
                case: q.id,
                file: await read(file.files[0]),
              }),
            "attachRefit",
          ),
        );
        if (q.request.access === "private") {
          small(p, "Private evidence. This case cannot be issued.");
          return;
        }
        const audience = field(
          p,
          "caseAudience",
          "Exchange permission",
          "team",
          q.request.access === "public" ? ["team", "public"] : ["team"],
        );
        const summary = block(p, "");
        audience.onchange = () => summary.replaceChildren();
        p.append(
          submit(
            "Preview permitted evidence",
            async () => {
              summary.replaceChildren();
              const params = { case: q.id, audience: audience.value };
              const {
                result: { preview },
              } = await request("preview", { id: meta.id, ...params });
              const entries = preview.snapshot.annotations;
              small(
                summary,
                "Includes the folded profile and " +
                  entries.length +
                  " permitted contributions. Inspect notes for identifying details. Kept locally until you transfer a copy.",
                "caution",
              );
              table(
                summary,
                "Permitted annotations",
                [
                  "Author",
                  "Contribution",
                  "Decision or fit",
                  "Bin",
                  "Reason",
                  "Permission",
                ],
                entries.map(({ author, body: v, kind }) => [
                  author,
                  kind,
                  v.verdict || v.method,
                  v.bin,
                  v.reason,
                  v.access,
                ]),
              );
              for (const { author, body: v, recorded } of entries) {
                small(
                  summary,
                  author +
                    " · " +
                    recorded +
                    " · " +
                    (v.fit
                      ? "Depth " +
                        fmt(v.fit.depth_ppm, 3) +
                        " ppm · masked " +
                        (v.mask.join(", ") || "none")
                      : "Confidence " + v.confidence),
                );
              }
              summary.append(
                submit(
                  "Issue this copy",
                  () =>
                    download(
                      "issue",
                      { ...params, expect: preview.checksum },
                      meta,
                    ),
                  "issueCase",
                ),
              );
              return "Preview " + preview.checksum.slice(0, 12);
            },
            "previewCase",
          ),
        );
        p.append(summary);
      });
      const check = more(out, "Check a copy against this campaign");
      const file = upload(check, "copyFile", "Returned copy · JSON");
      check.append(
        submit(
          "Check issuance",
          async () => {
            const { result } = await request("check-copy", {
              id: meta.id,
              file: await read(file.files[0]),
            });
            return (
              "Issued · " +
              result.checked.checksum.slice(0, 12) +
              " · " +
              result.checked.audience
            );
          },
          "checkIssue",
        ),
      );
    },
  );
}
