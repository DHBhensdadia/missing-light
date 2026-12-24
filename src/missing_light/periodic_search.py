"""Weighted box profiles, sensitivity sweep and competing periodic clocks."""

import math
from dataclasses import asdict

import numpy as np

from .activity import Vector
from .evidence import CaseError, Document
from .periodic_inputs import Data
from .variation_search import Boxes


def event_counts(boxes: Boxes, t: Vector, p: float) -> Vector:
    """Count distinct cycles per phase, including boxes that straddle phase zero."""
    m = boxes.size
    # Unwrap the ranges of box centres and merge consecutive overlaps before folding.
    center = t / p * m
    start = boxes.start + np.rint((center - boxes.start) / m).astype(int) * m
    stop = start + (boxes.stop - boxes.start) % m
    start[1:] = np.maximum(start[1:], stop[:-1])
    change = np.bincount(start % m, minlength=m) - np.bincount(stop % m, minlength=m)
    return np.asarray(np.cumsum(change) + np.sum(stop // m - start // m), dtype=float)


def profile(
    data: Data,
    p: float,
    h: float,
    *,
    omit: np.ndarray[tuple[int, ...], np.dtype[np.bool_]] | None = None,
) -> Document:
    """Evaluate every phase at one period and duration, retaining the positive maximum."""
    t, y, w = data.time, data.flux, data.weight
    if omit is not None:
        t, y, w = t[~omit], y[~omit], w[~omit]
    boxes = Boxes(t, p, h / 24)
    m = boxes.size
    empty = dict(hours=h, phases=m, covered=0, sensitive=0, responsive=0, peak=None)
    if len(t) < 8:
        return empty
    count = boxes.sums(np.ones_like(t))
    cycles = event_counts(boxes, t, p)
    inside = boxes.sums(w)
    total = w.sum()
    outside = total - inside
    use = (
        (count >= 4)
        & (count <= len(t) - 4)
        & (cycles >= 2)
        & (inside > total * 1e-12)
        & (outside > total * 1e-12)
    )
    if not np.any(use):
        return empty
    norm = inside * outside / total
    numerator = -boxes.sums(w * (y - np.average(y, weights=w)))
    score = np.full(m, -np.inf)
    score[use] = numerator[use] / np.sqrt(norm[use])
    k = int(np.argmax(score))
    error = 1 / math.sqrt(norm[k])
    loss = float(score[k] * error)
    sensitive = use & (norm >= (data.limits.threshold / data.limits.depth[0]) ** 2)
    # Lowering each in-box sample by D adds D / error to that template's score.
    injected = score + data.limits.depth[0] * np.sqrt(np.maximum(0, norm))
    responsive = sensitive & (injected >= data.limits.threshold)
    peak = dict(
        period=p,
        hours=h,
        epoch=k * p / m,
        phase_index=k,
        score=float(score[k]),
        loss_ppm=loss,
        error_ppm=error,
        cycles=int(cycles[k]),
        samples=int(count[k]),
    )
    return dict(
        hours=h,
        phases=m,
        covered=int(use.sum()),
        sensitive=int(sensitive.sum()),
        responsive=int(responsive.sum()),
        peak=peak,
    )


def best(results: list[Document]) -> Document | None:
    return max(
        (r["peak"] for r in results if r["peak"] is not None),
        key=lambda v: v["score"],
        default=None,
    )


def membership(data: Data, peak: Document) -> np.ndarray[tuple[int, ...], np.dtype[np.bool_]]:
    if peak.get("phase_index") is None:
        dt = (data.time - peak["epoch"] + peak["period"] / 2) % peak["period"] - peak["period"] / 2
        return np.asarray((dt > -peak["hours"] / 48) & (dt <= peak["hours"] / 48), dtype=bool)
    return Boxes(data.time, peak["period"], peak["hours"] / 24).at(peak["phase_index"]) > 0


def contrast(data: Data, peak: Document) -> Document:
    inside = membership(data, peak)
    cycle = np.rint((data.time - peak["epoch"]) / peak["period"]).astype(int)
    sets = [~inside, inside & (cycle % 2 == 0), inside & (cycle % 2 == 1)]
    samples = [int(x.sum()) for x in sets]
    counts = [len(np.unique(cycle[x])) for x in sets[1:]]
    if min(samples) < 2 or min(counts) < 2:
        return dict(status="insufficient parity support", cycles=counts)
    means = [float(np.average(data.flux[x], weights=data.weight[x])) for x in sets]
    var = [1 / float(data.weight[x].sum()) for x in sets]
    even, odd = means[0] - means[1], means[0] - means[2]
    sigma = abs(even - odd) / math.sqrt(var[1] + var[2])
    both = min(even / math.sqrt(var[0] + var[1]), odd / math.sqrt(var[0] + var[2])) >= 4
    return dict(
        status="alternating" if both and sigma >= 4 else "inconclusive",
        cycles=counts,
        even_ppm=even,
        odd_ppm=odd,
        difference_sigma=sigma,
    )


def _harmonics(
    data: Data, first: Document, grid: list[Document]
) -> tuple[list[Document], Document]:
    p = first["period"]
    alternatives = []
    aligned = []
    for ratio in (0.5, 1.0, 2.0):
        period = p * ratio
        if ratio == 1:
            fit: Document | None = first
        else:
            fits = [profile(data, period, h) for h in data.limits.hours if h < period * 6]
            fit = best(fits)
        aligned.append(
            dict(
                ratio=ratio,
                period=period,
                fit=fit,
                within_grid=data.limits.periods[0] <= period <= data.limits.periods[1],
            )
        )
        if fit is not None:
            if ratio != 1:
                alternatives.append(dict(fit, kind="half" if ratio < 1 else "double"))
            if ratio <= 1:
                aligned[-1]["parity"] = contrast(data, fit)
    # A second independent clock must survive removal of the primary boxes and
    # drift by a full duration relative to an exact commensurability.
    omit = membership(data, first)
    residual = []
    for trial in grid:
        other = trial["period"]
        nominal = min((p / 2, p * 2), key=lambda x: abs(other - x))
        if abs(other / nominal - 1) > 0.06:
            continue
        rival = best([profile(data, other, h, omit=omit) for h in trial["hours"]])
        if rival is not None:
            drift = abs(other / nominal - 1) * data.span * 24
            residual.append(dict(rival, relative_drift_hours=drift))
    second = max(residual, key=lambda r: r["score"], default=None)
    status = "ambiguous"
    if first["score"] >= data.limits.threshold:
        if any(r.get("parity", {}).get("status") == "alternating" for r in aligned):
            status = "alternating depths"
        if (
            second
            and second["score"] >= data.limits.threshold
            and second["cycles"] >= 3
            and second["relative_drift_hours"] > max(first["hours"], second["hours"])
        ):
            status = "near-ratio pair" if status == "ambiguous" else "conflicting evidence"
            alternatives.append(dict(second, kind="residual"))
    return alternatives, dict(status=status, clocks=aligned, residual=second)


def competitors(grid: list[Document], span: float) -> list[Document]:
    peaks = []
    for i, row in enumerate(grid):
        if row["peak"] is None:
            continue
        if all(
            other["peak"] is None or row["peak"]["score"] >= other["peak"]["score"]
            for other in grid[max(0, i - 1) : i + 2]
        ):
            peaks.append(row["peak"])
    selected: list[Document] = []
    for item in sorted(peaks, key=lambda v: -v["score"]):
        if all(
            abs(item["period"] / r["period"] - 1) * span * 24 >= min(item["hours"], r["hours"])
            for r in selected
        ):
            selected.append(dict(item, kind="leader" if not selected else "peak"))
        if len(selected) == 5:
            break
    return selected


def correlation(data: Data, leader: Document | None) -> Document:
    """Screen for persistent short-lag noise outside the leading clock."""
    lag = None
    pairs = 0
    if leader:
        keep = ~membership(data, leader)
        sector = np.asarray([r["sector"] for r in data.rows])
        delta = np.diff(data.time)
        adjacent = np.zeros(len(delta), dtype=bool)
        for i in range(len(data.sectors)):
            same = (sector[:-1] == i) & (sector[1:] == i)
            if same.any():
                step = np.median(delta[same])
                adjacent |= same & (np.abs(delta - step) <= 0.1 * step)
        adjacent &= keep[:-1] & keep[1:]
        pairs = int(adjacent.sum())
        if pairs >= 30:
            z = np.clip(data.flux * np.sqrt(data.weight), -3, 3)
            left, right = z[:-1][adjacent], z[1:][adjacent]
            if np.ptp(left) > 0 and np.ptp(right) > 0:
                lag = float(np.corrcoef(left, right)[0, 1])
    return dict(pairs=pairs, lag_one=lag, flagged=lag is not None and abs(lag) >= 0.5)


def search(data: Data) -> Document:
    cfg = data.limits
    grid = cfg.grid(data.span, len(data.rows))
    tested = []
    for trial in grid:
        fits = [profile(data, trial["period"], h) for h in trial["hours"]]
        trial.update(widths=fits, peak=best(fits))
        tested.extend(fits)
    peaks = competitors(grid, data.span)
    fraction = min((r["sensitive"] / r["phases"] for r in tested), default=0.0)
    coverage = min((r["covered"] / r["phases"] for r in tested), default=0.0)
    scatter = (
        float(np.median(np.abs(data.flux) * np.sqrt(data.weight))) * 1.4826 if data.rows else None
    )
    response = min((r["responsive"] / r["phases"] for r in tested), default=0.0)
    noise = correlation(data, peaks[0] if peaks else None)
    crossed = bool(peaks and peaks[0]["score"] >= cfg.threshold)
    summary = dict(
        noise=noise,
        threshold_crossed=crossed,
        min_responsive=response,
        limits=asdict(cfg),
        grid=grid,
        phase_trials=sum(x["phases"] for x in tested),
        min_sensitive=fraction,
        min_covered=coverage,
        scatter_ratio=scatter,
    )
    status = "insufficient coverage"
    family: Document = {}
    if peaks:
        first = peaks[0]
        others, family = _harmonics(data, first, grid)
        peaks = [first, *others, *peaks[1:]]
        if noise["flagged"] or (scatter is not None and scatter > 2):
            status = "unresolved variability"
        elif crossed:
            status = "unresolved candidate"
        elif (
            noise["lag_one"] is not None
            and response >= 0.9
            and all(not r["excluded_hours"] for r in grid)
            and (max(data.exposure) * 48 <= min(cfg.hours))
        ):
            status = "sensitive null"
    return dict(**summary, status=status, alternatives=peaks, family=family)


def proposed(data: Data, p: float, epoch: float, hours: float) -> Document:
    if (
        not 0.05 <= p <= 1000
        or not 0.01 <= hours < 6 * p
        or data.span / p > 5000
        or not math.isfinite(epoch)
    ):
        raise CaseError("Check supplied clock and duration below a quarter period.")
    candidate: Document = dict(
        period=p,
        epoch=epoch % p,
        hours=hours,
        kind="proposed",
        phase_index=None,
        loss_ppm=None,
        error_ppm=None,
        score=None,
    )
    mask = membership(data, candidate)
    if mask.any() and not mask.all():
        means = [np.average(data.flux[x], weights=data.weight[x]) for x in (~mask, mask)]
        err = math.sqrt(sum(1 / float(data.weight[x].sum()) for x in (~mask, mask)))
        loss = float(means[0] - means[1])
        candidate.update(loss_ppm=loss, error_ppm=err, score=loss / err)
    return candidate
