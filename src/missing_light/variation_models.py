"""Correlated stellar baselines and conditional comparison-star correction."""

import math
from dataclasses import dataclass
from decimal import Decimal

import numpy as np

from .activity import Mask, Stream, Vector, mad
from .evidence import CaseError, Document, Observation


@dataclass
class Fit:
    baseline: Vector
    diagnostics: Document
    uncertainty: Vector | None = None


def exponential(s: Stream, tau: float, amplitude: float) -> Fit:
    """Exact scalar OU filter and fixed-interval smoother, reset across each gap."""
    if not tau > 0 or not amplitude > 0:
        raise CaseError("Expected positive covariance parameters.")
    variance = amplitude**2
    white = s.white**2
    level = np.zeros_like(s.flux)
    var = np.zeros_like(s.flux)
    cost = 0.0
    for a, b in s.segments:
        predicted = 0.0
        prior = variance
        for i in range(a, b):
            if i > a:
                rho = math.exp(-(s.time[i] - s.time[i - 1]) / tau)
                predicted = rho * level[i - 1]
                prior = rho * rho * var[i - 1] + (1 - rho * rho) * variance
            if s.keep[i]:
                error = s.flux[i] - predicted
                total = prior + white
                cost += math.log(total) + error**2 / total
                level[i] = predicted + prior / total * error
                var[i] = prior * white / total
            else:
                level[i] = predicted
                var[i] = prior
        for i in range(b - 2, a - 1, -1):
            rho = math.exp(-(s.time[i + 1] - s.time[i]) / tau)
            next_var = rho * rho * var[i] + (1 - rho * rho) * variance
            weight = var[i] * rho / next_var
            level[i] += weight * (level[i + 1] - rho * level[i])
            var[i] += weight**2 * (var[i + 1] - next_var)
    return Fit(
        level,
        dict(hours=tau * 24, amplitude_ppm=amplitude * 1e6, deviance=float(cost)),
        np.sqrt(np.maximum(0.0, var)),
    )


def correlated(s: Stream, hours: float) -> Fit:
    tau = hours / 24
    if tau < s.cadence or tau > s.time[-1]:
        raise CaseError("Covariance time outside cadence and observation span.")
    scale = max(s.white, mad(s.flux[s.keep]))
    return min(
        (exponential(s, tau, f * scale) for f in (0.125, 0.5, 1.0, 2.0)),
        key=lambda fit: fit.diagnostics["deviance"],
    )


def _align(obs: Observation, other: Observation, tolerance: float) -> Vector:
    if other.metadata["observation"] != obs.metadata["observation"]:
        raise CaseError("Different observation identifiers.")
    ref = Decimal(other.metadata["reference_jd"]) - Decimal(obs.metadata["reference_jd"])
    samples = sorted(
        (
            r
            for r in obs.samples.values()
            if r.time is not None and r.flux is not None and not r.quality
        ),
        key=lambda r: Decimal(r.time or "0"),
    )
    values = []
    for r in samples:
        p = other.samples.get(r.cadence)
        if (
            p is None
            or p.time is None
            or p.flux is None
            or p.quality
            or (abs(float(Decimal(p.time) - Decimal(r.time or "0") + ref)) > tolerance)
        ):
            raise CaseError("Incomplete or misaligned reference cadences.")
        values.append(p.flux)
    y = np.asarray(values)
    if np.median(y) <= 0:
        raise CaseError("Nonpositive reference flux.")
    return np.asarray(y / np.median(y) - 1, dtype=float)


def shared(
    s: Stream, obs: Observation, comparisons: list[Observation], holdouts: list[Observation]
) -> Fit:
    """Select reference columns without looking at target residuals in the event."""
    if not comparisons:
        raise CaseError("No comparison stars supplied.")
    if s.keep.all() or (~s.keep).sum() < 3:
        raise CaseError("Supply a supported exclusion clock for the reference screen.")
    refs = []
    records = []
    seen = {obs.metadata["target"].casefold()}
    parents = {obs.metadata["source_sha256"]}
    for ref in [*holdouts, *comparisons]:
        target = ref.metadata["target"]
        source = ref.metadata["source_sha256"]
        entry: Document = dict(target=target, source=ref.fingerprint, held_out=ref in holdouts)
        records.append(entry)
        if target.casefold() in seen or (source and source in parents):
            entry.update(reason="Duplicate source or host")
            continue
        seen.add(target.casefold())
        parents.add(source)
        try:
            y = _align(obs, ref, 0.45 * s.cadence)
        except CaseError as exc:
            entry.update(reason=str(exc))
            continue
        train = y[s.keep]
        scale = mad(train)
        loss = float(np.median(train) - np.median(y[~s.keep]))
        noise = max(1e-12, mad(np.diff(train)) / math.sqrt(2))
        entry.update(loss_ppm=1e6 * loss)
        if loss > max(3 * noise / math.sqrt(int((~s.keep).sum())), 0.5 * scale):
            entry.update(reason="Possible shared eclipse")
        elif entry["held_out"]:
            entry.update(reason="Explicit holdout")
        elif scale <= 1e-12 or np.allclose(y, s.flux, atol=1e-12, rtol=1e-10):
            entry.update(reason="Flat or duplicate series")
        else:
            refs.append((y - np.median(train)) / scale)
            entry.update(reason=None)
    if not refs:
        return Fit(
            np.zeros_like(s.flux), dict(reason="No usable comparison modes", references=records)
        )
    design = np.column_stack(refs)
    indices = np.flatnonzero(s.keep)

    # Blocked predictions choose the penalty only on the out-of-event training stream.
    def predict(train: Mask, penalty: float) -> Vector:
        x = design[train]
        center = x.mean(axis=0)
        x = x - center
        z = s.flux[train]
        gram = x.T @ x + np.eye(len(refs)) * penalty * len(train)
        beta = np.linalg.solve(gram, x.T @ (z - z.mean()))
        return np.asarray((design - center) @ beta + z.mean(), dtype=float)

    def score(penalty: float) -> float:
        errors: list[float] = []
        for block in np.array_split(indices, 4):
            keep = s.keep.copy()
            keep[block] = False
            errors.extend((s.flux[block] - predict(keep, penalty)[block]) ** 2)
        return float(np.mean(errors))

    penalties = [0.001, 0.01, 0.1, 1.0, 10.0]
    losses = [score(v) for v in penalties]
    choice = int(np.argmin(losses))
    return Fit(
        predict(s.keep, penalties[choice]),
        dict(
            references=records,
            penalty=penalties[choice],
            validation_mse=losses[choice],
            reference_count=len(refs),
            improves_validation=losses[choice] < np.var(s.flux[s.keep]).item(),
            uncorrected_mse=float(np.var(s.flux[s.keep])),
        ),
    )
