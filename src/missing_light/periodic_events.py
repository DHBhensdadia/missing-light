"""Exposure-integrated observability and sample provenance for each clock."""

import math
from collections import defaultdict
from decimal import Decimal

import numpy as np

from .activity import Mask
from .evidence import Document
from .periodic_inputs import Data
from .periodic_search import membership


def _union(pieces: list[tuple[float, float]]) -> list[list[float]]:
    result: list[list[float]] = []
    for a, b in sorted(pieces):
        if result and a <= result[-1][1] + 1e-10:
            result[-1][1] = max(b, result[-1][1])
        else:
            result.append([a, b])
    return result


def _window(data: Data, center: float, width: float, indices: list[int], weight: float) -> Document:
    """Integrate the overlap of every rectangular exposure with the predicted box."""
    pieces = []
    individual = []
    members = []
    sum_w = sum_sq = 0.0
    for i in indices:
        offset = (float(data.time[i]) - center) * 24
        exposure = float(data.exposure[i]) * 24
        a = max(-width / 2, offset - exposure / 2)
        b = min(width / 2, offset + exposure / 2)
        if b - a < 1e-10:
            continue
        frac = (b - a) / exposure
        w = float(data.weight[i])
        sum_sq += w * frac**2
        sum_w += w * frac
        pieces.append((a, b))
        members.append(i)
        if frac * math.sqrt(w) * data.limits.depth[0] >= data.limits.threshold:
            individual.append((a, b))
    sampled = _union(pieces)
    fraction = min(1.0, sum(b - a for a, b in sampled) / width)
    norm = sum_sq - sum_w**2 / weight if weight else 0.0
    limit = data.limits.threshold / math.sqrt(norm) if norm > weight * 1e-12 else None
    status = "missed" if not members else "full" if fraction >= 1 - 1e-8 else "partial"
    return dict(
        status=status,
        fraction=fraction,
        indices=members,
        sampled_hours=sampled,
        single_sensitive_hours=_union(individual),
        limit_ppm=limit,
        sensitive=limit is not None and limit <= data.limits.depth[0],
    )


def visibility(data: Data, peak: Document, keep: Mask) -> tuple[list[Document], list[Document]]:
    """Count visits as well as unobserved cycles between visits."""
    p, h, epoch = peak["period"], peak["hours"], peak["epoch"]
    margin = max(s["exposure_s"] for s in data.sectors) / 172800
    first = math.ceil((-margin - h / 48 - epoch) / p)
    last = math.floor((data.span + margin + h / 48 - epoch) / p)
    totals = [
        dict(name=s["name"], full=0, partial=0, missed=0, sensitive=0, samples=0)
        for s in data.sectors
    ]
    if not any(s["start"] is not None for s in data.sectors):
        return [], totals
    weights = [0.0] * len(totals)
    for i in np.flatnonzero(keep):
        weights[data.rows[i]["sector"]] += float(data.weight[i])
    events = []
    for k in range(first, last + 1):
        center = epoch + p * k
        low, high = center - h / 48, center + h / 48
        start, stop = np.searchsorted(data.time, [low - margin, high + margin])
        indices = [i for i in range(start, stop) if keep[i]]
        item = _window(data, center, h, indices, sum(weights))
        visits = []
        for j, sector in enumerate(data.sectors):
            half = sector["exposure_s"] / 172800
            if (
                sector["start"] is None
                or high <= sector["start"] - half
                or low >= sector["stop"] + half
            ):
                continue
            subset = [i for i in indices if data.rows[i]["sector"] == j]
            local = _window(data, center, h, subset, weights[j])
            totals[j][local["status"]] += 1
            totals[j]["samples"] += len(local["indices"])
            totals[j]["sensitive"] += int(local["sensitive"])
            visits.append(
                dict(
                    sector=j,
                    status=local["status"],
                    fraction=local["fraction"],
                    sensitive=local["sensitive"],
                    samples=len(local["indices"]),
                )
            )
        item.update(
            cycle=k,
            center=center,
            jd=format(Decimal(data.origin) + Decimal(str(center)), "f"),
            start=low,
            stop=high,
            sectors=visits,
        )
        events.append(item)
    return events, totals


def fold(data: Data, peak: Document, keep: Mask) -> Document:
    p = peak["period"]
    relative = (data.time - peak["epoch"]) / p
    cycles = np.floor(relative + 0.5).astype(int)
    phase = relative - cycles
    result: Document = dict(phase=phase.tolist(), cycle=cycles.tolist())
    for name, bound, count in (("orbit", 0.5, 96), ("transit", 1.5 * peak["hours"] / 24 / p, 48)):
        groups: list[list[int]] = [[] for _ in range(count)]
        for i in np.flatnonzero(keep & (phase >= -bound) & (phase < bound)):
            key = int((phase[i] + bound) * count / (2 * bound))
            groups[min(count - 1, key)].append(int(i))
        bins = []
        for j, members in enumerate(groups):
            info: Document = dict(
                left=(2 * j / count - 1) * bound,
                right=(2 * (j + 1) / count - 1) * bound,
                indices=members,
                mean_ppm=None,
                error_ppm=None,
                cycles=0,
                dominant_fraction=None,
            )
            if members:
                weights = data.weight[members]
                by_cycle: dict[int, float] = defaultdict(float)
                for index in members:
                    by_cycle[int(cycles[index])] += float(data.weight[index])
                total = float(weights.sum())
                info.update(
                    mean_ppm=float(np.average(data.flux[members], weights=weights)),
                    error_ppm=1 / math.sqrt(total),
                    cycles=len(by_cycle),
                    dominant_fraction=max(by_cycle.values()) / total,
                )
            bins.append(info)
        result[name] = bins
    return result


def detail(data: Data, peak: Document, primary: Document | None) -> Document:
    keep: Mask = np.ones(len(data.rows), dtype=bool)
    if peak["kind"] == "residual" and primary is not None:
        keep = ~membership(data, primary)
    inside = membership(data, peak) & keep
    events, totals = visibility(data, peak, keep)
    outside = keep & ~inside
    level = (
        float(np.average(data.flux[outside], weights=data.weight[outside]))
        if outside.any()
        else None
    )
    cycle = np.rint((data.time - peak["epoch"]) / peak["period"]).astype(int)
    by_cycle: dict[int, list[int]] = defaultdict(list)
    for i in np.flatnonzero(inside):
        by_cycle[int(cycle[i])].append(int(i))
    for event in events:
        ids = by_cycle[event["cycle"]]
        event.update(in_box=ids, loss_ppm=None)
        if ids and level is not None:
            event["loss_ppm"] = level - float(np.average(data.flux[ids], weights=data.weight[ids]))
    return dict(
        **peak,
        baseline_ppm=level,
        masked=np.flatnonzero(~keep).tolist(),
        events=events,
        sectors=totals,
        fold=fold(data, peak, keep),
    )
