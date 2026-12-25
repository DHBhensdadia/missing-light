"""Freeze a period-free search before opening a separate timing reference."""

from pathlib import Path

import numpy as np

from .event_learning import estimate, restore
from .event_sequence import LIMIT, overlap, peaks, read, scan
from .event_shape import measure, physical
from .evidence import CaseError, Document, decode, fields, read_input, text
from .job_plan import fingerprint
from .pixel_inputs import bounded

FORMAT = "direct-events/1"


def find(path: Path, model: Path, *, refit: bool = False) -> Document:
    wrapper = restore(model)
    m = wrapper["model"]
    c, info = read(path)
    weights = {k: np.asarray(v, dtype=float) for k, v in m["weights"].items()}
    series = scan(c, weights)
    arms: Document = {}
    for j, name in enumerate(("sequence", "box")):
        threshold = m["thresholds"][j]
        events, truncated = peaks(c, series[j], threshold)
        if name == "sequence":
            for event in events:
                result = measure(c, event)
                rapid = estimate(c, result, m) if result else None
                event.update(
                    estimate=rapid, flags=result["flags"] if result else ["Unresolved profile"]
                )
                if result:
                    event["profile"] = result
                if refit or rapid is None:
                    event["physical"] = physical(c, event)
        arms[name] = dict(
            events=events,
            truncated=truncated,
            threshold=threshold,
            evaluated=int(np.isfinite(series[j]).sum()),
        )
    data = dict(
        version=FORMAT,
        info=info,
        model=wrapper["checksum"],
        seed=m["seed"],
        training=m["training"],
        factor=m["factor"],
        origin=c.origin,
        hour=c.t.tolist(),
        flux=c.flux.tolist(),
        seconds=(c.exp * 3600).tolist(),
        noise=c.sigma,
        refit=refit,
        methods=arms,
    )
    return dict(result=data, checksum=fingerprint(data))


def match(found: list[Document], truth: list[Document]) -> list[tuple[int, int, float]]:
    """Maximize matches first, then total overlap. Disjoint intervals cannot cross."""
    order = sorted(range(len(found)), key=lambda i: found[i]["center"])
    previous: list[tuple[int, float, list[tuple[int, int, float]]]] = [
        (0, 0.0, []) for _ in range(len(truth) + 1)
    ]
    for i in order:
        p = found[i]
        current = [previous[0]]
        for j, r in enumerate(truth):
            best = max(previous[j + 1], current[-1])
            ratio = overlap((p["center"] - r["center"]) * 24, p["hours"], r["hours"])
            if ratio >= 0.3:
                n, total, pairs = previous[j]
                best = max(best, (n + 1, total + ratio, [*pairs, (i, j, ratio)]))
            current.append(best)
        previous = current
    return previous[-1][2]


def evaluate(events: list[Document], truth: list[Document]) -> Document:
    pairs = match(events, truth)
    rows = []
    for i, j, ratio in pairs:
        p, r = events[i], truth[j]
        delta = (p["center"] - r["center"]) * 1440
        item: Document = dict(prediction=i, reference=j, minutes=delta, iou=ratio)
        estimate = p.get("estimate")
        if estimate:
            item["refined_minutes"] = (estimate["center"][1] - r["center"]) * 1440
            hit = {}
            for name in ("center", "hours", "depth_ppm"):
                lo, _, hi = estimate[name]
                if r[name] is not None:
                    hit[name] = lo <= r[name] <= hi
            if len(hit) == 3:
                hit["joint"] = all(hit.values())
            item["covered"] = hit
        rows.append(item)
    coverage = {}
    for name in ("center", "hours", "depth_ppm", "joint"):
        sample = [v["covered"][name] for v in rows if name in v.get("covered", {})]
        coverage[name] = dict(hits=sum(sample), tested=len(sample))
    return dict(
        matches=rows,
        missed=sorted(set(range(len(truth))) - {j for _, j, _ in pairs}),
        extra=sorted(set(range(len(events))) - {i for i, _, _ in pairs}),
        median_absolute_minutes=float(np.median([abs(x["minutes"]) for x in rows]))
        if rows
        else None,
        coverage=coverage,
    )


def audit(report: Path, reference: Path) -> Document:
    wrapper = fields(decode(read_input(report)), {"result", "checksum"})
    data = wrapper["result"]
    if (
        not isinstance(data, dict)
        or data.get("version") != FORMAT
        or fingerprint(data) != wrapper["checksum"]
    ):
        raise CaseError("Search version or checksum mismatch.")
    answer = fields(decode(read_input(reference)), {"id", "sample", "kind", "events"})
    if answer["id"] != data["info"]["id"] or answer["sample"] != data["info"]["sample"]:
        raise CaseError("Timing reference belongs to a different observation.")
    kind = text(answer["kind"], "reference type", 100)
    if not isinstance(answer["events"], list) or len(answer["events"]) > 512:
        raise CaseError("Use at most 512 reference intervals.")
    truth: list[Document] = []
    for entry in answer["events"]:
        r = fields(entry, {"center", "hours", "depth_ppm"})
        h = bounded(
            r["center"], "reference JD", data["origin"], data["origin"] + data["hour"][-1] / 24
        )
        d = bounded(r["hours"], "duration", 0.001, 240.0)
        if r["depth_ppm"] is not None:
            bounded(r["depth_ppm"], "depth", 0.001, 1e6)
        if truth and (h - truth[-1]["center"]) * 24 < 0.5 * (truth[-1]["hours"] + d):
            raise CaseError("Order the reference intervals and resolve overlaps.")
        truth.append(r)
    methods = {}
    for name, arm in data["methods"].items():
        if len(arm["events"]) > LIMIT:
            raise CaseError("Excessive prediction count.")
        methods[name] = dict(**evaluate(arm["events"], truth), truncated=arm["truncated"])
    return dict(
        version="event-audit/1",
        kind=kind,
        info=data["info"],
        search=wrapper["checksum"],
        reference=fingerprint(answer),
        expected=len(truth),
        methods=methods,
    )
