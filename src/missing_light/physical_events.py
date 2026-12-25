"""Local nuisance fits and conditional, last-visit depth prediction."""

import math
from dataclasses import dataclass

import numpy as np

from .activity import Vector
from .evidence import CaseError, Document
from .periodic_inputs import Data
from .physical_disk import profile
from .sparse_events import jd, segments


@dataclass
class Event:
    info: Document
    t: Vector
    exp: Vector
    y: Vector
    root: Vector
    basis: Vector
    rho: Vector | None = None

    def innovations(self, weighted: Vector) -> Vector:
        if self.rho is None:
            return weighted
        # Conditional innovations of an exponential covariance, along the time axis.
        z = weighted.copy()
        z[..., 1:] = (weighted[..., 1:] - self.rho * weighted[..., :-1]) / np.sqrt(1 - self.rho**2)
        return z

    def project(self, x: Vector) -> Vector:
        return x - self.basis @ (self.basis.T @ x)

    def evaluate(self, model: Document, trace: bool = False) -> Document:
        if self.rho is not None:
            raise CaseError("Use covariance-aware diagnostics for correlated fits.")
        loss = profile(model, self.t, self.exp)
        a = self.project(loss * self.root)
        f = self.project(self.y * self.root)
        ss = float(a @ a)
        if ss < 1e-14:
            raise CaseError("Insufficient exposure support for this path.")
        amp = -float(a @ f) / ss
        r = f + a
        lag = float(r[1:] @ r[:-1]) / max(float(r @ r), 1e-20)
        out = dict(
            cycle=self.info["cycle"],
            scale=amp,
            sigma=1 / math.sqrt(ss),
            gain_chi2=(amp - 1) ** 2 * ss,
            lag=lag,
            rms_ppm=float(np.sqrt(np.mean((r / self.root) ** 2))),
        )
        if trace:
            out.update(
                hours=self.t.tolist(),
                exposure_h=self.exp.tolist(),
                loss_ppm=loss.tolist(),
                residual_ppm=(r / self.root).tolist(),
                uncertainty_ppm=(1 / self.root).tolist(),
            )
        return out


def _event(
    data: Data, i: int, j: int, day: float, width: float, period: float, info: Document
) -> Event | None:
    t = (data.time[i:j] - day) * 24
    exp = data.exposure[i:j] * 24
    left = t + exp / 2 < -0.9 * width
    right = t - exp / 2 > 0.9 * width
    if (
        min(left.sum(), right.sum()) < 3
        or min(((t > 0) & (t < width / 2)).sum(), ((t <= 0) & (t > -width / 2)).sum()) < 2
        or max(exp) > width / 3
    ):
        return None
    off = left | right
    y = data.flux[i:j]
    root = np.sqrt(data.weight[i:j])
    design = np.column_stack((np.ones_like(t), t / width))
    matrix = design * root[:, None]
    trend = np.linalg.lstsq(matrix[off], (y * root)[off], rcond=None)[0]
    line = design @ trend
    if np.min(line) < -9e5:
        return None
    noise = ((y - line) * root)[off]
    factor = max(1.0, math.sqrt(float(noise @ noise) / (len(noise) - 2)))
    adjacent = off[1:] & off[:-1]
    residual = np.clip((y - line) * root / factor, -3, 3)
    lag = float((residual[1:] * residual[:-1])[adjacent].sum()) / max(
        float(residual[off] @ residual[off]), 1e-12
    )
    factor *= math.sqrt((1 + max(0, lag)) / (1 - min(0.9, max(0, lag))))
    level = 1 + line * 1e-6
    y = (y - line) / level
    root = root * level / factor
    basis = np.linalg.qr(design * root[:, None])[0]
    # Local timing is a nuisance. Estimate it independently of other visits
    # so the last visit cannot move any training sample or its baseline.
    trial = dict(k=0.08, b=0.5, hours=width, period_h=period * 24, fraction=1.0, q=[0.4, 0.4])
    shifts = np.linspace(-0.16, 0.16, 65) * width
    template = profile(trial, (t[None, :] - shifts[:, None]).ravel(), np.tile(exp, len(shifts)))
    a = template.reshape(len(shifts), -1) * root
    a -= (a @ basis) @ basis.T
    score = -(a @ (root * y)) / np.maximum(1e-12, np.linalg.norm(a, axis=1))
    idx = int(np.argmax(score))
    timed = bool(score[idx] >= 5 and 0 < idx < len(score) - 1)
    offset = float(shifts[idx]) if timed else 0.0
    info.update(
        status="aligned" if timed else "clock fixed",
        offset_min=offset * 60,
        mid_jd=jd(data, day + offset / 24),
        level_ppm=float(trend[0]),
        slope_ppm_h=float(trend[1]) / width,
        noise_scale=factor,
        baseline_lag=lag,
        sector=data.rows[i]["sector"],
        rows=[i, j],
    )
    return Event(info, t - offset, exp, y, root, basis)


def collect(
    data: Data, epoch: float, period: float, width: float
) -> tuple[list[Event], list[Document]]:
    first = math.ceil((-epoch - width / 48) / period)
    last = math.floor((data.span - epoch + width / 48) / period)
    if last - first >= 128:
        raise CaseError("Limit the clock to 128 cycles.")
    runs = segments(data)
    events: list[Event] = []
    audit = []
    used = 0
    for cycle in range(first, last + 1):
        day = epoch + cycle * period
        info: Document = dict(cycle=cycle, predicted_jd=jd(data, day), status="gap")
        audit.append(info)
        lo, hi = np.searchsorted(data.time, [day - 1.5 * width / 24, day + 1.5 * width / 24])
        if lo == hi:
            continue
        info["status"] = "incomplete coverage"
        for a, b in runs:
            i, j = max(a, int(lo)), min(b, int(hi))
            if i >= j or not data.time[i] < day < data.time[j - 1]:
                continue
            if used + j - i > 6000 or len(events) >= 32:
                raise CaseError("Limit supported windows to 6000 samples in 32 visits.")
            visit = _event(data, i, j, day, width, period, info)
            if visit:
                events.append(visit)
                used += j - i
            break
    return events, audit


def prediction(events: list[Event], model: Document) -> Document:
    """Predict the final amplitude with and without extra between-visit scatter."""
    estimates = [v.evaluate(model) for v in events]
    y = np.array([v["scale"] for v in estimates])
    var = np.array([v["sigma"] ** 2 for v in estimates])
    excess = max(0.0, float(np.var(y[:-1], ddof=1) - var[:-1].mean()))

    def score(extra: float) -> Document:
        w = 1 / (var[:-1] + extra)
        mean = float(np.average(y[:-1], weights=w))
        variance = float(var[-1] + extra + 1 / w.sum())
        z = (float(y[-1]) - mean) / math.sqrt(variance)
        return dict(
            mean=mean,
            sigma=math.sqrt(variance),
            z=z,
            log_score=-0.5 * (z * z + math.log(2 * math.pi * variance)),
        )

    return dict(
        training=[v["cycle"] for v in estimates[:-1]],
        held_out=estimates[-1],
        model=model,
        constant=score(0.0),
        variable=score(excess),
        extra_variance=excess,
    )
