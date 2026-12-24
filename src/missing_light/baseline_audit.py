"""Measure cleaning losses with paired development controls and delayed injections."""

import math
from dataclasses import asdict, dataclass
from importlib.metadata import version
from pathlib import Path

from .baseline import Series, Settings, Trend, predicted
from .baseline_inspect import STAGES
from .evidence import CaseError, Document, decode, read_input
from .job_plan import fingerprint
from .trial_design import curve_at, manifest_at
from .trial_methods import search
from .trial_models import NULLS
from .trial_score import match

STEPS = ("input", *STAGES)


class Unsupported(Exception):
    """At least one arm cannot be compared over the same timestamps."""


@dataclass
class Run:
    masks: set[int]
    events: set[int]
    flux: dict[str, list[float]]
    results: dict[str, Document]
    power: dict[str, list[float]]


def _search(
    times: list[float], values: list[float], grid: Document
) -> tuple[Document, list[float]]:
    scores: list[float] = []
    item = search(dict(time=times, flux=values), grid, "box", spectrum=scores)
    item.pop("decision")
    item["alert"] = item["score"] >= grid["threshold"]
    return item, scores


def _correct(data: Series, trend: Trend) -> list[float]:
    if None in trend:
        raise Unsupported
    return data.corrected(trend)


def reduce_curve(data: Series, grid: Document, freeze: Run | None = None) -> Run:
    """The detection pipeline has no access to the planted clock."""
    if freeze is None:
        first, _, mask, positive = data.initial()
    else:
        mask = freeze.masks
        first = data.fit(set())
        positive = data.fit(mask) if mask else first
    flux = dict(input=data.flux, intact=_correct(data, first), positive=_correct(data, positive))
    results: dict[str, Document] = {}
    power: dict[str, list[float]] = {}
    for stage, values in flux.items():
        results[stage], power[stage] = _search(data.time, values, grid)
    candidate = results["positive"]
    events = (
        predicted(data.time, candidate["epoch"], candidate["period"], grid["hours"])
        if (candidate["alert"])
        else set()
    )
    if events - mask:
        flux["protected"] = _correct(data, data.fit(mask | events))
        results["protected"], power["protected"] = _search(data.time, flux["protected"], grid)
    else:
        flux["protected"] = flux["positive"]
        results["protected"] = candidate
        power["protected"] = power["positive"]
    return Run(mask, events, flux, results, power)


def _rank(scores: list[float], idx: int) -> int | None:
    if not scores or not scores[idx]:
        return None
    return 1 + sum(x > scores[idx] for x in scores)


def metrics(
    times: list[float], signal: list[float], reference: list[float], target: Document
) -> Document:
    """Project on the exact sampled deficit. Fold shape moments on fixed support."""
    orbit = target["orbit"]
    cycles = set(target["support"]["cycles"])
    use = [
        i
        for i, v in enumerate(reference)
        if v > 0 and round((times[i] - orbit["epoch"]) / orbit["period"]) in cycles
    ]
    if not use:
        raise Unsupported
    scale = sum(reference[i] * signal[i] for i in use) / sum(reference[i] ** 2 for i in use)
    pos = [
        (max(signal[i], 0), math.remainder(times[i] - orbit["epoch"], orbit["period"])) for i in use
    ]
    total = sum(y for y, t in pos)
    peak = max(y for y, t in pos)
    mid = 1440 * sum(y * t for y, t in pos) / total if total else None
    width = (
        total / peak * target["exposure_s"] / 60 / len(target["support"]["cycles"]) if peak else 0.0
    )
    return dict(
        depth_ppm=scale * max(reference[i] for i in use) * 1e6,
        retained_percent=100 * scale,
        centroid_minutes=mid,
        equivalent_minutes=width,
    )


def changes(steps: dict[str, Document], duration: float, limit: float) -> Document:
    base = steps["input"]
    first: Document = {}
    for name, item in steps.items():
        mid = item["centroid_minutes"]
        shift = None if mid is None else mid - base["centroid_minutes"]
        width = 100 * (item["equivalent_minutes"] / base["equivalent_minutes"] - 1)
        item.update(shift_minutes=shift, width_change_percent=width)
        reasons = dict(
            depth=abs(100 - item["retained_percent"]) >= limit,
            timing=shift is None or abs(shift) >= duration * 1440 * limit / 100,
            width=abs(width) >= limit,
            rank=item["rank"] != base["rank"],
        )
        item["changes"] = [key for key, changed in reasons.items() if changed]
        for reason in item["changes"]:
            first.setdefault(reason, name)
    return first


def _difference(x: list[float], y: list[float]) -> list[float]:
    return [a - b for a, b in zip(x, y, strict=True)]


def _evaluate(
    curves: dict[str, Document], cfg: Settings, target: Document, grid: Document, limit: float
) -> Document:
    times = curves["original"]["time"]
    runs = {}
    for arm, curve in curves.items():
        if times != curve["time"]:
            raise CaseError("Expected paired timestamps.")
        runs[arm] = reduce_curve(Series.prepare(times, curve["flux"], cfg), grid)
    orig = runs["original"]
    inj = runs["injected"]
    idx = min(
        range(len(grid["periods"])),
        key=lambda k: abs(grid["periods"][k] - target["orbit"]["period"]),
    )
    reference = _difference(orig.flux["input"], inj.flux["input"])
    steps = {}
    veto = False
    for stage in STEPS:
        item = metrics(times, _difference(orig.flux[stage], inj.flux[stage]), reference, target)
        result = inj.results[stage]
        control = orig.results[stage]
        original_match = match(target, control)
        veto |= control["alert"] and original_match != "none"
        item.update(
            rank=_rank(inj.power[stage], idx),
            prediction=result,
            match=match(target, result),
            original_match=original_match,
            controls={k: runs[k].results[stage] for k in NULLS},
        )
        steps[stage] = item
    first = changes(steps, target["support"]["duration"], limit)

    # Delay the additive loss until the original flags or the original clock are fixed.
    data = Series.prepare(times, inj.flux["input"], cfg)
    later = reduce_curve(data, grid, freeze=orig)
    fixed = _correct(data, data.fit(orig.masks | orig.events))
    final = orig.flux["protected"]
    delayed = {}
    for name, values in (
        ("after_flags", later.flux["protected"]),
        ("after_clock", fixed),
        ("after_correction", _difference(final, reference)),
    ):
        prediction, scores = _search(times, values, grid)
        measure = metrics(times, _difference(final, values), reference, target)
        measure.update(
            rank=_rank(scores, idx), prediction=prediction, match=match(target, prediction)
        )
        delayed[name] = measure
    return dict(
        steps=steps,
        first_change=first,
        delayed=delayed,
        veto=veto,
        grid_period=grid["periods"][idx],
        masks={k: dict(positive=len(r.masks), predicted=len(r.events)) for k, r in runs.items()},
    )


def _compare(groups: list[list[Document]]) -> list[Document]:
    """Compare score cuts at a shared zero-null budget and shared exact recovery."""
    hits = [
        sorted([r["prediction"]["score"] for r in group if r["match"] == "exact"], reverse=True)
        for group in groups
    ]
    count = min(map(len, hits))
    # A tie at the boundary cannot be split without an extra ranking rule.
    while count and any(len(h) > count and h[count - 1] == h[count] for h in hits):
        count -= 1
    output = []
    for group, scores in zip(groups, hits, strict=True):
        nulls = [r["controls"][k]["score"] for r in group for k in NULLS]
        cutoff = max(nulls, default=None)
        threshold = scores[count - 1] if count else None
        output.append(
            dict(
                eligible=len(group),
                controls=len(nulls),
                alerted={k: sum(r["controls"][k]["alert"] for r in group) for k in NULLS},
                recovered=sum(r["prediction"]["alert"] and r["match"] == "exact" for r in group),
                above_max_null=dict(
                    strict_cut=cutoff,
                    recovered=sum(v > cutoff for v in scores) if cutoff is not None else None,
                ),
                matched=dict(
                    recovered=count,
                    inclusive_cut=threshold,
                    alerts=sum(v >= threshold for v in nulls) if threshold else None,
                ),
            )
        )
    return output


def audit(directory: Path, configs: list[Settings], limit: float) -> Document:
    if not 0 < limit <= 100 or not 1 <= len(configs) <= 24 or len(set(configs)) != len(configs):
        raise CaseError("Use 1 to 24 distinct settings and a change percentage in (0,100].")
    public = directory / "curves"
    manifest = manifest_at(public)
    truth = decode(read_input(directory / "truth.json"))
    if fingerprint(truth) != manifest["commitment"]:
        raise CaseError("The answer key and trial inputs differ.")
    grid = manifest["search"]
    reports: list[Document] = []
    for target in truth["targets"]:
        keys = target["arms"]
        if any(k not in manifest["curves"] for k in keys.values()):
            raise CaseError("Missing study arm.")
        curves = {arm: curve_at(public, manifest, keys[arm]) for arm in (*NULLS, "injected")}
        results: list[Document | None] = []
        status = "eligible"
        if not target["support"]["eligible"] or target["control"]["score"] is None:
            status = "insufficient events"
        else:
            for config in configs:
                try:
                    results.append(_evaluate(curves, config, target, grid, limit))
                except Unsupported:
                    results.append(None)
            if None in results:
                status = "incomplete support"
            elif target["control"]["veto"] or any(r and r["veto"] for r in results):
                status = "pre-existing"
        reports.append(
            dict(
                target=target["target"],
                stage=target["stage"],
                group=target["group"],
                support=target["support"],
                exposure_s=target["exposure_s"],
                status=status,
                orbit=target["orbit"],
                control=target["control"],
                results=results,
            )
        )
    size = len(configs)
    groups = [
        [r["results"][i]["steps"][step] for r in reports if r["status"] == "eligible"]
        for step in STEPS
        for i in range(size)
    ]
    summaries = _compare(groups)
    comparison = {step: summaries[i * size : (i + 1) * size] for i, step in enumerate(STEPS)}
    return dict(
        version="baseline-audit/1",
        study=fingerprint(manifest),
        grid=grid,
        settings=[asdict(c) for c in configs],
        change_percent=limit,
        comparison=comparison,
        targets=reports,
        astropy=version("astropy"),
        numpy=version("numpy"),
    )
