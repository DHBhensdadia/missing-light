"""Circular template correlations followed by native-time likelihood fits."""

import math

import numpy as np

from .activity import Vector
from .evidence import CaseError, Document
from .periodic_search import competitors
from .transit_kernel import SHAPES, Series, shape


def scores(
    s: Series, p: float, hours: list[float], m: int, y: Vector, names: tuple[str, ...]
) -> tuple[Vector, list[Vector]]:
    """Round to m phase cells for screening. Keep weights and levels by sector."""
    delta = np.fft.fftfreq(m) * p
    cross = np.zeros((len(hours) * len(names), m))
    norm = np.zeros_like(cross)
    separate = []
    for mask in s.visits:
        if not mask.any():
            separate.append(np.zeros_like(cross))
            continue
        w = s.weight[mask]
        exp = float(s.data.exposure[mask][0])
        index = np.rint(s.data.time[mask] * (m / p)).astype(int) % m
        sums = np.fft.rfft(np.bincount(index, weights=w, minlength=m))
        flux = np.fft.rfft(np.bincount(index, weights=w * y[mask], minlength=m))
        curves = np.array([shape(name, delta, h / 24, exp) for h in hours for name in names])
        kernel = np.fft.rfft(curves).conj()
        numerator = np.fft.irfft(kernel * flux, n=m)
        denom = np.fft.irfft(np.fft.rfft(curves**2).conj() * sums, n=m)
        denom -= np.fft.irfft(kernel * sums, n=m) ** 2 / w.sum()
        cross += numerator
        norm += denom
        separate.append(
            np.where(denom > w.sum() * 1e-12, numerator / np.sqrt(np.maximum(denom, 1e-25)), 0.0)
        )
    ok = norm > s.weight.sum() * 1e-12
    return np.where(ok, cross / np.sqrt(np.maximum(norm, 1e-25)), 0.0), separate


def refine(s: Series, seed: Document, known: Vector | None = None) -> Document | None:
    """Adjust period around the span midpoint to reduce period and phase coupling."""
    p0 = seed["period"]
    cfg = s.data.limits
    width = seed["hours"] / 24
    dp = 2 * cfg.drift * width / (math.ceil(s.data.span / p0) + 1)
    phase = width / 12
    middle = round((s.data.span / 2 - seed["epoch"]) / p0)
    best = s.measure(seed, known)
    for scale in (1.0, 0.35, 0.12, 0.04):
        base = best or seed
        for i in (0, -1, 1):
            p = base["period"] + dp * scale * i
            if not cfg.periods[0] <= p <= cfg.periods[1] or width >= p / 4:
                continue
            for j in (0, -1, 1):
                if best and i == j == 0:
                    continue
                epoch = base["epoch"] + middle * (base["period"] - p) + phase * scale * j
                fit = s.measure(dict(seed, period=p, epoch=epoch), known)
                if fit and (best is None or fit["score"] > best["score"]):
                    best = fit
    return best


def scan(s: Series, known: Vector | None = None) -> Document:
    cfg = s.data.limits
    grid = cfg.grid(s.data.span, len(s.y))
    names = SHAPES if known is None else SHAPES[:2]
    y = s.y if known is None else s.project(s.y, known)
    trials: list[Document] = []
    boxes: list[Document] = []
    local: list[Document | None] = [None] * len(s.visits)
    spectrum = []
    cost = 0
    for trial in grid:
        p, widths = trial["period"], trial["hours"]
        if not widths:
            continue
        m = max(128, 1 << math.ceil(math.log2(24 * p * 24 / min(widths))))
        cost += m * len(widths) * len(names) * len(s.visits)
        if m > 16384 or cost > 120_000_000:
            raise CaseError("Narrow the period or duration range for template screening.")
        values, separate = scores(s, p, widths, m, y, names)

        def peak(
            array: Vector,
            box: bool = False,
            *,
            widths: list[float] = widths,
            m: int = m,
            p: float = p,
        ) -> Document:
            family = array.reshape(len(widths), len(names), m)
            section = family[:, 2:] if box else family[:, :2]
            a, b, k = np.unravel_index(int(section.argmax()), section.shape)
            return dict(
                period=p,
                epoch=float(k * p / m),
                hours=widths[a],
                shape="box" if box else names[b],
                score=float(section[a, b, k]),
            )

        top = peak(values)
        trials.append(dict(peak=top))
        row = dict(period=p, score=top["score"], phases=m, excluded_hours=trial["excluded_hours"])
        if known is None:
            box = peak(values, True)
            boxes.append(dict(peak=box))
            row["box_score"] = box["score"]
            for i, column in enumerate(separate):
                visit = peak(column)
                old = local[i]
                if visit["score"] > 0 and (old is None or visit["score"] > old["score"]):
                    local[i] = visit
        spectrum.append(row)

    def refined(items: list[Document]) -> list[Document]:
        candidates = []
        for raw in competitors(items, s.data.span):
            fit = refine(s, raw, known)
            if fit:
                candidates.append(fit)
        return sorted(candidates, key=lambda f: -f["score"])

    return dict(
        spectrum=spectrum,
        cell_visits=cost,
        individual=local,
        peaks=refined(trials),
        boxes=refined(boxes),
    )
