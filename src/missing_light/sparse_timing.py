"""Bounded timing paths on a predeclared trial clock with paired noise searches."""

import math
from decimal import Decimal

import numpy as np

from .activity import Vector
from .evidence import CaseError, Document, decimal_days
from .periodic_inputs import Data
from .sparse_events import Window, jd

STEPS = 17


def paths(cube: Vector, cycles: list[int]) -> tuple[Vector, Vector, list[int], list[int]]:
    """Maximize the sum of unit-variance scores over rigid and bounded paths."""
    n, rows, states = cube.shape
    levels = np.arange(states)
    distance = abs(levels[:, None] - levels)
    best = cube[:, 0, :]
    back = []
    for i in range(1, rows):
        gap = cycles[i] - cycles[i - 1]
        allowed = distance <= (states // 2) * gap
        choices = np.where(allowed, best[:, :, None], -np.inf)
        best = np.max(choices, axis=1) + cube[:, i, :]
        back.append(np.argmax(choices[0], axis=0))
    path = [int(np.argmax(best[0]))]
    for step in reversed(back):
        path.append(int(step[path[-1]]))
    # Search an affine ephemeris with both endpoints in the same timing band.
    left, right = np.indices((states, states)).reshape(2, -1)
    rigid = np.zeros((n, len(left)))
    lines = []
    for i, k in enumerate(cycles):
        fraction = (k - cycles[0]) / (cycles[-1] - cycles[0])
        index = np.rint(left + (right - left) * fraction).astype(int)
        rigid += cube[:, i, index]
        lines.append(index)
    winner = int(np.argmax(rigid[0]))
    return (
        np.max(rigid, axis=1) / math.sqrt(rows),
        np.max(best, axis=1) / math.sqrt(rows),
        [int(row[winner]) for row in lines],
        path[::-1],
    )


def _draw(
    win: Window, day: float, width: float, band: float, rng: np.random.Generator, count: int
) -> tuple[Vector, Vector, Vector] | None:
    """Standardize after estimating a linear trend from the two flanks alone."""
    before = win.time + win.exposure / 2 < day - width / 2 - band
    after = win.time - win.exposure / 2 > day + width / 2 + band
    if min(before.sum(), after.sum()) < 5:
        return None
    use = before | after
    w = win.weight[use]
    t = win.time - np.average(win.time[use], weights=w)
    slope = float((w * t[use]) @ win.flux[use]) / float(w @ (t[use] ** 2))
    residual = (win.flux - np.average(win.flux[use], weights=w) - slope * t) * np.sqrt(win.weight)
    length = min(8, int(before.sum()), int(after.sum()))
    blocks = np.vstack(
        [
            np.lib.stride_tricks.sliding_window_view(residual[mask], length)
            for mask in (before, after)
        ]
    )
    n = len(t)
    ids = rng.integers(len(blocks), size=(count, math.ceil(n / length)))
    block = blocks[ids].reshape(count, -1)[:, :n]
    step = np.diff(win.time)
    adjacent = (abs(step - np.median(step)) <= 0.1 * np.median(step)) & use[:-1] & use[1:]
    z = np.clip(residual, -3.0, 3.0)
    return rng.standard_normal((count, n)), block, np.vstack([z[:-1][adjacent], z[1:][adjacent]])


def _cell(
    win: Window, day: float, width: float, band: float, rng: np.random.Generator, count: int
) -> tuple[Vector, list[Document], Vector, Vector] | None:
    filters = []
    estimates = []
    for shift in np.linspace(-band, band, STEPS):
        center = day + float(shift)
        fit = win.fit(center, width)
        if fit is None or min(fit["left"], fit["right"]) < 5:
            return None
        item = win.filter(win.column(center, width))
        if item is None:
            return None
        filters.append(item[0])
        estimates.append(fit)
    nulls = _draw(win, day, width, band, rng, count)
    if nulls is None:
        return None
    samples = np.vstack([win.flux * np.sqrt(win.weight), *nulls[:2]])
    bank = np.stack(filters)
    return samples @ bank.T, estimates, bank @ bank.T, nulls[2]


def _compare(
    regular: Vector, flexible: Vector, observed: tuple[float, float], threshold: float
) -> Document:
    extra = flexible - regular
    gain = observed[1] - observed[0]
    n = len(regular)
    return dict(
        trials=n,
        regular_alerts=int((regular >= threshold).sum()),
        flexible_alerts=int((flexible >= threshold).sum()),
        additional_alerts=int(((flexible >= threshold) & (regular < threshold)).sum()),
        regular_p=float((1 + (regular >= observed[0]).sum()) / (n + 1)),
        flexible_p=float((1 + (flexible >= observed[1]).sum()) / (n + 1)),
        gain_p=float((1 + (extra >= gain).sum()) / (n + 1)),
        regular_q95=float(np.quantile(regular, 0.95)),
        flexible_q95=float(np.quantile(flexible, 0.95)),
    )


def timing(
    data: Data, runs: list[tuple[int, int]], clock: list[str], count: int, seed: int
) -> Document:
    epoch = float(Decimal(decimal_days(clock[0], "JD TDB")) - Decimal(data.origin))
    p, hours, minutes = map(float, clock[1:])
    width = hours / 24
    band = minutes / 1440
    if (
        not 0.05 <= p <= 1000
        or not 0.01 <= hours <= 240
        or not 0 < band <= width / 2
        or p <= 4 * width
        or not 32 <= count <= 1024
        or not 0 <= seed < 2**32
    ):
        raise CaseError("Check timing clock, half-width offset limit, control count and seed.")
    first = math.ceil(-epoch / p)
    last = math.floor((data.span - epoch) / p)
    if (
        last - first >= 256
        or (last - first + 1) * count > 65536
        or len(data.rows) * count > 6_000_000
    ):
        raise CaseError("Reduce timing span, visit size or control count.")
    result: Document = dict(
        epoch=clock[0],
        period_days=p,
        hours=hours,
        minutes=minutes,
        seed=seed,
        count=count,
        status="insufficient timing support",
    )
    rng = np.random.default_rng(seed)
    cells = []
    grams = []
    pairs = []
    cycles = []
    fits = []
    gaps = []
    for k in range(first, last + 1):
        day = epoch + k * p
        bounds = next((r for r in runs if data.time[r[0]] <= day <= data.time[r[1] - 1]), None)
        win = Window.around(data, bounds, day, 2 * width) if bounds else None
        group = _cell(win, day, width, band, rng, count) if win is not None else None
        if group is None:
            gaps.append(dict(cycle=k, jd=jd(data, day)))
            continue
        cells.append(group[0])
        fits.append(group[1])
        grams.append(group[2])
        pairs.append(group[3])
        cycles.append(k)
    result.update(gaps=gaps, used=len(cycles))
    if len(cycles) < 3:
        return result
    rigid, flex, straight, path = paths(np.stack(cells, axis=1), cycles)
    observed = float(rigid[0]), float(flex[0])
    # The expected score vector of a rigid injected signal is one column of
    # the filter Gram matrix times the depth in local standard errors.
    chosen = [f[j] for f, j in zip(fits, straight, strict=True)]
    info = sum(v["error_ppm"] ** -2 for v in chosen)
    depth = max(0.0, sum(v["depth_ppm"] / v["error_ppm"] ** 2 for v in chosen) / info)
    signal = np.stack(
        [g[:, j] * depth / v["error_ppm"] for g, j, v in zip(grams, straight, chosen, strict=True)]
    )
    linear, free, _, _ = paths(np.stack(cells, axis=1) + signal, cycles)
    result["regular_depth_ppm"] = depth
    controls = {}
    for i, name in enumerate(("white", "blocks")):
        sl = slice(1 + i * count, 1 + (i + 1) * count)
        controls[name] = _compare(rigid[sl], flex[sl], observed, data.limits.threshold)
        improvement = free[sl] - linear[sl]
        controls[name]["regular_train_p"] = float(
            (1 + (improvement >= observed[1] - observed[0]).sum()) / (1 + count)
        )
    rows = []
    for k, f, r, j in zip(cycles, fits, straight, path, strict=True):
        local = f[j]
        values = [v["score"] for v in f]
        peak = max(max(values), 0.0) ** 2
        support = [v["center"] for v in f if max(v["score"], 0.0) ** 2 >= peak - 1]
        rows.append(
            dict(
                cycle=k,
                jd=jd(data, local["center"]),
                depth_ppm=local["depth_ppm"],
                error_ppm=local["error_ppm"],
                score=values[j],
                scores=values,
                offset_min=minutes * (j - 8) / 8,
                linear_min=minutes * (r - 8) / 8,
                profile_minutes=[(v - epoch - k * p) * 1440 for v in (min(support), max(support))],
                at_limit=j in {0, 16},
            )
        )
    status = "no resolved variation"
    if observed[1] >= data.limits.threshold and all(
        max(c["gain_p"], c["flexible_p"], c["regular_train_p"]) <= 0.05 for c in controls.values()
    ):
        status = "timing candidate"
    x, y = np.hstack(pairs)
    lag = None
    if len(x) >= 24 and np.ptp(x) > 1e-6 and np.ptp(y) > 1e-6:
        lag = float(np.corrcoef(x, y)[0, 1])
    result.update(lag_one=lag, pairs=len(x), raw_candidate=status == "timing candidate")
    if lag is not None and abs(lag) >= 0.5:
        status = "unresolved variability"
    elif lag is None and result["raw_candidate"]:
        status = "insufficient noise support"
    return dict(
        result,
        status=status,
        cycles=rows,
        controls=controls,
        regular_score=observed[0],
        flexible_score=observed[1],
        gain=observed[1] - observed[0],
    )
