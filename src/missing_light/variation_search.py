"""Compare sequential and simultaneous fits on exactly the same periodic boxes."""

import math
from time import perf_counter

import numpy as np

from .activity import Stream, Vector
from .evidence import CaseError, Document
from .variation_models import Fit, correlated

METHODS = ("input", "sequential", "joint", "short_gp", "long_gp", "shared")


def design(t: Vector, period: float) -> Vector:
    phase = 2 * np.pi * t / period
    x = np.column_stack(
        (np.ones_like(t), np.sin(phase), np.cos(phase), np.sin(2 * phase), np.cos(2 * phase))
    )
    q, r = np.linalg.qr(x)
    if np.min(abs(np.diag(r))) < 1e-7:
        raise CaseError("Degenerate harmonic model.")
    return np.asarray(q, dtype=float)


class Boxes:
    """Store one circular range of trial centres per observed sample."""

    def __init__(self, t: Vector, period: float, width: float):
        self.size = math.ceil(6 * period / width - 1e-10)
        center = np.remainder(t, period) * self.size / period
        half = self.size * width / (2 * period)
        a = np.ceil(center - half).astype(int)
        b = np.ceil(center + half).astype(int)
        self.wrap = (b >= self.size) | (a < 0)
        self.start = a % self.size
        self.stop = b % self.size

    def sums(self, values: Vector) -> Vector:
        delta = np.bincount(self.start, weights=values, minlength=self.size) - np.bincount(
            self.stop, weights=values, minlength=self.size
        )
        return np.asarray(np.cumsum(delta) + values[self.wrap].sum(), dtype=float)

    def at(self, k: int) -> Vector:
        return np.asarray(
            (self.wrap.astype(int) + (self.start <= k) - (self.stop <= k)), dtype=float
        )


def search(s: Stream, y: Vector, grid: Document, q: Vector | None = None) -> Document:
    """Profile a positive depth. Circular prefix sums avoid an N by phase matrix."""
    width = grid["hours"] / 24
    best: Document = dict(period=None, epoch=None, score=0.0, depth_ppm=None, alert=False)
    y = y - y.mean()
    if q is not None:
        y = y - q @ (q.T @ y)
    t = s.time
    for period in grid["periods"]:
        boxes = Boxes(t, period, width)
        m = boxes.size
        sums = boxes.sums
        count = sums(np.ones_like(t))
        cross = -sums(y)
        # Variance above width^2 / 4 certifies that no single event spans the box.
        spread = count * sums(t * t) - sums(t) ** 2
        use = (count >= 4) & (count < len(t) - 3) & (spread > (count * width / 2) ** 2)
        if q is None:
            norm = count * (1 - count / len(t))
        else:
            norm = count - sum(sums(col) ** 2 for col in q.T)
        use &= (norm > 1e-8) & (cross > 0)
        if not use.any():
            continue
        score = np.zeros(m)
        score[use] = cross[use] / (s.white * np.sqrt(norm[use]))
        k = int(np.argmax(score))
        if score[k] > best["score"]:
            best = dict(
                period=period,
                epoch=k * period / m,
                score=float(score[k]),
                depth_ppm=float(1e6 * cross[k] / norm[k]),
                samples=int(count[k]),
                alert=bool(score[k] >= grid["threshold"]),
            )
    return best


def reductions(
    s: Stream, grid: Document, rotation: Document, shared: Fit, *, traces: bool = False
) -> dict[str, Document]:
    """Timing includes each model and search. Nuisance frequency selection is shared."""
    width = grid["hours"]
    result: dict[str, Document] = {}
    for name in METHODS:
        start = perf_counter()
        try:
            q = None
            if name == "shared":
                fit = shared
                if "reason" in fit.diagnostics:
                    result[name] = dict(status="unavailable", **fit.diagnostics)
                    continue
            elif name in ("sequential", "joint"):
                p = rotation["period"]
                if p is None:
                    raise CaseError("Insufficient rotation support.")
                q = design(s.time, p)
                fit = Fit(q @ (q.T @ s.flux), dict(harmonic_period=p))
            elif name == "input":
                fit = Fit(np.zeros_like(s.flux), {})
            else:
                fit = correlated(s, width * (1 if name == "short_gp" else 5))
            if name == "joint":
                assert q is not None
                peak = search(s, s.flux, grid, q)
                if peak["period"] is not None:
                    period = peak["period"]
                    boxes = Boxes(s.time, period, width / 24)
                    box = boxes.at(round(peak["epoch"] * boxes.size / period))
                    fit.baseline = q @ (q.T @ (s.flux + box * peak["depth_ppm"] / 1e6))
            else:
                peak = search(s, s.flux - fit.baseline, grid)
            row = dict(status="ok", seconds=perf_counter() - start, **peak, **fit.diagnostics)
            if traces:
                if peak["period"] is not None:
                    boxes = Boxes(s.time, peak["period"], width / 24)
                    row["in_box"] = np.flatnonzero(
                        boxes.at(round(peak["epoch"] * boxes.size / peak["period"]))
                    ).tolist()
                else:
                    row["in_box"] = []
                row.update(
                    baseline_ppm=(fit.baseline * 1e6).tolist(),
                    sigma_ppm=None if fit.uncertainty is None else (fit.uncertainty * 1e6).tolist(),
                )
            result[name] = row
        except (CaseError, np.linalg.LinAlgError) as exc:
            result[name] = dict(status="unavailable", reason=str(exc))
    return result


def sensitivity(rows: dict[str, Document]) -> Document:
    valid = [k for k, r in rows.items() if r["status"] == "ok"]
    winners = [rows[k] for k in valid if rows[k]["period"] is not None]
    return dict(
        attempted=len(rows),
        completed=len(valid),
        alerts=[k for k in valid if rows[k]["alert"]],
        reversal=len({rows[k]["alert"] for k in valid}) > 1,
        periods=sorted({r["period"] for r in winners}),
        depth_ppm=sorted(r["depth_ppm"] for r in winners),
        maximum=max((rows[k]["score"] for k in valid), default=None),
    )
