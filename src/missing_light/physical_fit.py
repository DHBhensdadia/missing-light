"""Adaptive integration over circular geometry and quadratic limb priors."""

import itertools
import math
from dataclasses import dataclass

import numpy as np

from .activity import Vector
from .evidence import Document
from .physical_disk import Track, intensity, scaled_axis
from .physical_events import Event, prediction

# Coordinates are log radius, an angle clustering nodes near the limb, and duration.
_STEP = np.array([math.log(150) / 20, math.pi / 32, 0.075])
_CHILDREN = np.array(list(itertools.product((-0.25, 0.25), repeat=3)))


def _geometry(points: Vector, width: float) -> tuple[Vector, Vector, Vector]:
    k = np.exp(points[:, 0])
    return k, (1 + k) * np.sin(points[:, 1]), width * points[:, 2]


def _scores(
    events: list[Event],
    nodes: Vector,
    period_h: float,
    width: float,
    fraction: float,
    points: Vector,
) -> Vector:
    # Compute the weighted Gram matrix once per shape. All limb laws are
    # linear combinations of the same three occulted moments.
    laws = intensity(nodes) * fraction * 1e6
    quadratic = (laws[:, :, None] * laws[:, None, :]).reshape(len(laws), 9)
    result = np.empty((len(points), len(nodes)))
    for start in range(0, len(points), 64):
        part = points[start : start + 64]
        track = Track.build(*_geometry(part, width), period_h)
        cross = np.zeros((len(part), 3))
        gram = np.zeros((len(part), 3, 3))
        for event in events:
            basis = track.mean(event.t, event.exp) * event.root[None, :, None]
            x = event.innovations(basis.transpose(0, 2, 1))
            proj = x @ event.basis
            gram += x @ x.transpose(0, 2, 1) - proj @ proj.transpose(0, 2, 1)
            cross += x @ event.project(event.innovations(event.y * event.root))
        # Difference from a line. Lower is better.
        result[start : start + len(part)] = (
            2 * cross @ laws.T + gram.reshape(len(part), 9) @ quadratic.T
        )
    return result


@dataclass
class Grid:
    points: Vector
    scores: Vector
    volume: Vector
    width: float
    period_h: float
    fraction: float
    nodes: Vector

    def model(self, i: int, j: int) -> Document:
        k, b, d = _geometry(self.points[i : i + 1], self.width)
        axis = float(scaled_axis(k, b, d, self.period_h)[0])
        q = self.nodes[j]
        u = 2 * math.sqrt(q[0]) * float(q[1])
        return dict(
            k=float(k[0]),
            b=float(b[0]),
            hours=float(d[0]),
            axis=axis,
            inclination_deg=math.degrees(math.acos(b[0] / axis)),
            period_h=self.period_h,
            q=q.tolist(),
            u=[u, math.sqrt(q[0]) - u],
            fraction=self.fraction,
            grazing=bool(b[0] > 1 - k[0]),
            gain_chi2=-float(self.scores[i, j]),
        )

    def best(self, offset: int) -> Document:
        scores = self.scores[:, offset : offset + 25]
        i, j = np.unravel_index(scores.argmin(), scores.shape)
        return self.model(int(i), int(j) + offset)


def search(
    events: list[Event],
    nodes: Vector,
    period_h: float,
    width: float,
    fraction: float,
    levels: int = 7,
    checkpoint: list[Grid] | None = None,
) -> Grid:
    base = np.indices((20, 16, 8)).reshape(3, -1).T
    points = np.array([math.log(0.003), 0, 0.7]) + (base + 0.5) * _STEP
    volumes = np.ones(len(points))
    scores = _scores(events, nodes, period_h, width, fraction, points)
    for depth in range(levels):
        if checkpoint is not None and depth == levels - 2:
            checkpoint.append(Grid(points, scores, volumes, width, period_h, fraction, nodes))
        k, b, _ = _geometry(points, width)
        chosen = set()
        for start in range(0, len(nodes), 25):
            loss = scores[:, start : start + 25].min(axis=1)
            # Rescue narrow modes even when another family fits much better.
            for mask, count in [(k > 0, 32), (b > 1 - k, 8), (b <= 1 - k, 8), (b < 0.35, 4)]:
                idx = np.flatnonzero(mask & (volumes == 8.0**-depth))
                chosen.update(idx[np.argsort(loss[idx])[:count]].tolist())
        if not chosen:
            break
        split = np.array(sorted(chosen))
        children = points[split, None, :] + _STEP * 2.0**-depth * _CHILDREN
        new = children.reshape(-1, 3)
        added = _scores(events, nodes, period_h, width, fraction, new)
        points = np.vstack([np.delete(points, split, axis=0), new])
        scores = np.vstack([np.delete(scores, split, axis=0), added])
        volumes = np.r_[np.delete(volumes, split), np.full(len(new), 8.0 ** (-depth - 1))]
    return Grid(points, scores, volumes, width, period_h, fraction, nodes)


def interval(values: Vector) -> list[float]:
    return list(map(float, np.quantile(values, [0.16, 0.5, 0.84])))


def _summarize(grid: Grid, start: int, events: list[Event]) -> tuple[Document, Document]:
    score = grid.scores[:, start : start + 25]
    k, b, d = _geometry(grid.points, grid.width)
    # Uniform prior in b/(1+k), log k and duration. Preserve cell volumes.
    weight = (
        np.exp((score.min() - score) * 0.5) * (grid.volume * np.cos(grid.points[:, 1]))[:, None]
    )
    weight /= weight.sum()
    rng = np.random.default_rng(1673)
    i, j = np.unravel_index(rng.choice(weight.size, 4096, p=weight.ravel()), weight.shape)
    draws = dict(
        k=k[i],
        b=b[i],
        hours=d[i],
        axis=scaled_axis(k[i], b[i], d[i], grid.period_h),
        q1=grid.nodes[j + start, 0],
        q2=grid.nodes[j + start, 1],
    )
    paths: list[Document] = []
    for label, mask in [("Full", b <= 1 - k), ("Grazing", b > 1 - k), ("Central", b < 0.35)]:
        if not mask.any():
            continue
        row, col = np.unravel_index(np.where(mask[:, None], score, np.inf).argmin(), score.shape)
        model = grid.model(int(row), int(col) + start)
        delta = float(score[row, col] - score.min())
        if label == "Central" and (delta > 9 or paths[0]["model"]["b"] < 0.35):
            continue
        paths.append(
            dict(
                label=label,
                delta_chi2=delta,
                model=model,
                visits=[event.evaluate(model, True) for event in events],
            )
        )
    paths.sort(key=lambda p: p["delta_chi2"])
    best = paths[0]["model"]
    warnings = []
    if any(p["delta_chi2"] <= 9 for p in paths[1:]):
        warnings.append("Multiple paths fit within Δχ² 9")
    if (
        best["k"] < 0.0031
        or best["k"] > 0.44
        or not 0.71 < best["hours"] / grid.width < 1.29
        or best["b"] / (1 + best["k"]) > 0.997
    ):
        warnings.append("Optimum near a search limit")
    if any(abs(v["lag"]) > 0.35 for v in paths[0]["visits"]):
        warnings.append("Structured residuals")
    if any(abs(v["scale"] - 1) > 4 * v["sigma"] for v in paths[0]["visits"]):
        warnings.append("Check depth consistency")
    cells = 1 / float((weight.sum(axis=1) ** 2).sum())
    if cells < 8:
        warnings.append("Concentrated grid weights")
    return dict(
        prior="broad" if start == 0 else "atmosphere",
        paths=paths,
        grazing_weight=float(weight[b > 1 - k].sum()),
        effective_cells=cells,
        intervals={key: interval(v) for key, v in draws.items()},
        warnings=warnings,
    ), draws


def fit(
    events: list[Event], nodes: Vector, period: float, width: float, fraction: float
) -> list[tuple[Document, Document]]:
    train = search(events[:-1], nodes, 24 * period, width, fraction) if len(events) >= 3 else None
    grid = search(events, nodes, 24 * period, width, fraction)
    results = []
    for start in range(0, len(nodes), 25):
        best = grid.best(start)
        if best["gain_chi2"] < 36:
            continue
        summary, draws = _summarize(grid, start, events)
        summary["prediction"] = (
            prediction(events, train.best(start))
            if train and train.best(start)["gain_chi2"] >= 36
            else None
        )
        results.append((summary, draws))
    return results
