"""Signed box contrasts with a shared maximum over phase, width and direction."""

import math

import numpy as np

from .activity import Vector
from .evidence import CaseError, Document
from .periodic_inputs import Data
from .reliability_search import resample, tail
from .sparse_events import segments
from .vet_variability import harmonics, offsets


def _basis(x: Vector) -> Vector:
    u, s, _ = np.linalg.svd(x, full_matrices=False)
    return u[:, s > s[0] * 1e-8]


def _primary(y: Vector, x: Vector, box: Vector) -> Document | None:
    basis = _basis(x)
    a = box - basis @ (basis.T @ box)
    norm = float(np.linalg.norm(a))
    if not norm or norm <= np.linalg.norm(box) * 1e-6:
        return None
    z = -float(y @ a) / norm
    return dict(score=z, depth=z / norm, sigma=1 / norm)


def _fragments(data: Data, keep: np.typing.NDArray[np.bool_]) -> list[tuple[int, int]]:
    parts = []
    start = 0
    for i, j in segments(data):
        idx = np.flatnonzero(keep[i:j])
        if len(idx):
            for chunk in np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1):
                parts.append((start, start + len(chunk)))
                start += len(chunk)
    return parts


def scan(
    data: Data, epoch: float, period: float, width: float, trials: int, blocks: list[int], seed: int
) -> Document:
    ratio = width / (24 * period)
    n = 2 * math.ceil(4 / ratio)
    if n > 8192 or (n * 3 + len(data.rows)) * trials * (len(blocks) + 1) > 120_000_000:
        raise CaseError("Reduce trials or choose a shorter period relative to the duration.")
    time = data.time - epoch
    phase = (time / period) % 1
    distance = np.minimum(phase, 1 - phase)
    root = np.sqrt(data.weight)
    design = np.column_stack((offsets(data), harmonics(time, period))) * root[:, None]
    y = data.flux * root
    primary = _primary(y, design, root * (distance <= ratio / 2))
    keep = distance > 0.75 * ratio + data.exposure / (2 * period)
    out: Document = dict(
        primary=primary,
        grid=n,
        points=[],
        nulls=[],
        secondary=None,
        other=None,
        bright=None,
        same_width={},
        threshold=None,
    )
    if keep.sum() < 12:
        return out
    # Phase windows never wrap across the masked primary. Prefix sums give
    # the fitted depth after projecting out all shared nuisance columns.
    order = np.argsort(phase[keep], kind="stable")
    p = phase[keep][order]
    cycles = np.floor(time[keep] / period)[order]
    root = root[keep]
    basis = _basis(design[keep])
    y = y[keep]
    centers = np.tile(np.arange(n) / n, 3)
    widths = np.repeat([0.5, 1.0, 1.5], n)
    half = widths * ratio / 2
    left = np.searchsorted(p, centers - half)
    right = np.searchsorted(p, centers + half, side="right")

    def total(values: Vector) -> Vector:
        acc = np.concatenate(
            (np.zeros((len(values), 1)), np.cumsum(values[:, order], axis=1)), axis=1
        )
        return np.asarray(acc[:, right] - acc[:, left], dtype=float)

    weight = total((root**2)[None, :])[0]
    norm2 = weight - (total(basis.T * root) ** 2).sum(axis=0)
    visits = np.zeros(len(left), int)
    # Two disjoint edges at the start and end of a single observed orbit
    # must not be treated as a repeated feature at the opposite phase.
    inner_left = np.searchsorted(p, centers - half / 2, side="right")
    inner_right = np.searchsorted(p, centers + half / 2)
    for c in np.unique(cycles):
        hits = np.r_[0, np.cumsum(cycles == c)]
        visits += (hits[inner_left] > hits[left]) & (hits[right] > hits[inner_right])
    eligible = np.minimum(centers, 1 - centers) >= half + 0.75 * ratio
    valid = eligible & (visits >= 2) & (norm2 > weight * 1e-8)
    norm = np.sqrt(np.where(valid, norm2, 1))
    out.update(eligible=int(eligible.sum()), supported=int(valid.sum()))
    if not valid.any():
        return out

    def scores(values: Vector) -> Vector:
        residual = values - (values @ basis) @ basis.T
        return -total(residual * root) / norm

    score = scores(y[None, :])[0]
    # Show sensitivity to harmonic removal on the same rows. Never select
    # additional peaks or increase the search family using this comparison.
    base = _basis(design[keep, :-4])
    raw_y = y - base @ (base.T @ y)
    raw_norm2 = weight - (total(base.T * root) ** 2).sum(axis=0)
    raw_depth = -total((raw_y * root)[None, :])[0] / np.where(valid, raw_norm2, 1)
    runs = _fragments(data, keep)
    out["runs"] = [[a, b] for a, b in runs]
    residual = y - basis @ (basis.T @ y)
    peak = float(np.max(np.abs(score[valid])))
    rng = np.random.default_rng(seed)
    # Fixed design, seed and test family. Refit nuisance terms in every draw.
    for size in [0, *blocks]:
        maxima = []
        for start in range(0, trials, 24):
            k = min(24, trials - start)
            sample = rng.standard_normal((k, len(y)))
            if size:
                for a, b in runs:
                    if b - a >= 2 * size:
                        sample[:, a:b] = resample(rng, residual[a:b], size, k)
                    else:
                        signs = rng.choice([-1, 1], size=(k, 1))
                        sample[:, a:b] = signs * residual[a:b]
            maxima.extend(np.max(np.abs(scores(sample)[:, valid]), axis=1).tolist())
        out["nulls"].append(
            dict(
                block=size,
                maxima=maxima,
                tail=tail(maxima, peak),
                short_rows=sum(b - a for a, b in runs if b - a < 2 * size),
                q95=float(np.quantile(maxima, 0.95, method="higher")),
            )
        )
    threshold = max(g["q95"] for g in out["nulls"])
    out["threshold"] = threshold
    points = []
    for i in np.flatnonzero(valid):
        z = float(score[i])
        points.append(
            dict(
                index=int(i % n),
                phase=float(centers[i]),
                scale=float(widths[i]),
                cycles=int(visits[i]),
                samples=int(right[i] - left[i]),
                score=z,
                depth=float(z / norm[i]),
                sector_only_ppm=float(raw_depth[i]),
                sigma=float(1 / norm[i]),
                limit=float(threshold / norm[i]),
            )
        )
    out["points"] = points

    def peak_at(group: list[Document], sign: int) -> Document | None:
        best = max(group, key=lambda v: sign * v["score"], default=None)
        if not best or sign * best["score"] <= 0:
            return None
        return dict(best, tails=[tail(g["maxima"], abs(best["score"])) for g in out["nulls"]])

    second = peak_at(points, 1)
    if second:
        separate = [
            r
            for r in points
            if abs(r["phase"] - second["phase"]) > (r["scale"] + second["scale"]) * ratio / 2
        ]
        out["other"] = peak_at(separate, 1)
    same = [r for r in points if r["scale"] == 1]
    out.update(
        secondary=second,
        bright=peak_at(points, -1),
        same_width=dict(dip=peak_at(same, 1), bright=peak_at(same, -1)),
    )
    return out
