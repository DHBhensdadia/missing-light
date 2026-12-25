"""Held-cycle prediction with training-only model selection."""

import math

import numpy as np

from .activity import Vector
from .evidence import Document
from .periodic_inputs import Data
from .vet_events import template


def harmonics(time: Vector, period: float) -> Vector:
    angle = math.tau * (time / period % 1)
    return np.column_stack((np.sin(angle), np.cos(angle), np.sin(2 * angle), np.cos(2 * angle)))


def offsets(data: Data) -> Vector:
    ids = np.asarray([row["sector"] for row in data.rows])
    return np.column_stack([ids == i for i in np.unique(ids)]).astype(float)


def _wave(time: Vector, y: Vector, root: Vector, base: Vector, days: float) -> Document:
    out: Document = dict(period=days, gain=None, amplitudes=None, phases=None)
    if len(y) < 12 or np.ptp(time) < days:
        return out
    x = base[:, np.any(base, axis=0)] * root[:, None]
    design = np.column_stack((x, harmonics(time, days) * root[:, None]))
    fit, _, rank, _ = np.linalg.lstsq(design, y, rcond=1e-8)
    if rank != design.shape[1] or len(y) <= rank:
        return out
    null = y - x @ np.linalg.lstsq(x, y, rcond=None)[0]
    r = y - design @ fit
    pairs = fit[-4:].reshape(2, 2)
    out.update(
        gain=float(null @ null - r @ r),
        amplitudes=[math.hypot(a, b) for a, b in pairs],
        phases=[math.atan2(a, b) / math.tau % 1 for a, b in pairs],
    )
    return out


def compare(
    data: Data,
    epoch: float,
    period: float,
    width: float,
    rotation: float | None,
    visits: list[Document],
) -> Document:
    time = data.time - epoch
    cycle = np.floor(time / period + 0.5)
    t = (time - cycle * period) * 24
    root = np.sqrt(data.weight)
    y = data.flux * root
    base = offsets(data)
    periods = list(
        dict.fromkeys([period / 2, period, 2 * period] + ([rotation] if rotation else []))
    )
    off = np.abs(t) > 0.75 * width + 12 * data.exposure
    waves = [_wave(time[off], y[off], root[off], base[off], d) for d in periods]
    dips = [(flat, -template(t, data.exposure * 24, width, flat)) for flat in (0.0, 0.5, 0.85)]
    smooth = [(d, harmonics(time, d)) for d in periods]
    # A full-sector median can include the test data. Re-estimate each
    # offset's scale on training rows only before fitting any candidate.
    raw = np.array([r["raw"] for r in data.rows])
    folds = []
    for v in visits:
        train = cycle != v["cycle"]
        i, j = v["rows"]
        active = np.any(base[train], axis=0)
        if not np.all(base[i:j, active].sum(axis=1)):
            continue
        intercepts = base[:, active]
        if train.sum() < len(intercepts[0]) + 8:
            continue
        levels = np.array([np.median(raw[train & (col == 1)]) for col in intercepts.T])
        if np.any(levels <= 0):
            continue
        scale = intercepts @ levels
        use = scale > 0
        response = np.zeros_like(y)
        response[use] = (raw[use] / scale[use] - 1) * 1e6 * root[use]
        selected: dict[str, Document] = {}

        candidates: list[tuple[str, Vector, float | None, float | None]] = []
        for d, wave in smooth:
            candidates.append(("wave", wave, d, None))
            for flat, dip in dips:
                candidates.append(("combined", np.column_stack((wave, dip)), d, flat))
        for flat, dip in dips:
            candidates.append(("dip", dip, None, flat))
        for label, extra, days, floor in candidates:
            x = np.column_stack((intercepts, extra)) * root[:, None]
            coef, _, rank, _ = np.linalg.lstsq(x[train], response[train], rcond=1e-8)
            if rank != x.shape[1]:
                continue
            if floor is not None and coef[-1] < 0:
                # Constrain the fitted dimming to be nonnegative.
                coef[:-1] = np.linalg.lstsq(x[train, :-1], response[train], rcond=1e-8)[0]
                coef[-1] = 0
            residual = response - x @ coef
            loss = float(residual[train] @ residual[train])
            if label not in selected or loss < selected[label]["training"]:
                selected[label] = dict(
                    period=days,
                    flat=floor,
                    training=loss,
                    test=float(residual[i:j] @ residual[i:j]),
                )

        if len(selected) == 3:
            folds.append(dict(cycle=v["cycle"], rows=[i, j], models=selected))
    scores = (
        {k: sum(f["models"][k]["test"] for f in folds) for k in ("wave", "dip", "combined")}
        if folds
        else {}
    )
    return dict(
        waves=waves,
        folds=folds,
        scores=scores,
        preferred=min(scores, key=scores.__getitem__) if scores else None,
    )
