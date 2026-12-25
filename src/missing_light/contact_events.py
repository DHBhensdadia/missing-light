"""Event measurements on unbroken observing segments."""

import math
from dataclasses import dataclass

import numpy as np

from .activity import Vector
from .contact_diagnostics import noise, rivals, symmetry
from .contact_fit import Fit, Samples, edges, fit, symmetric
from .evidence import CaseError, Document
from .periodic_inputs import Data
from .sparse_events import jd, segments, visit_lag


@dataclass(frozen=True)
class Flux:
    state: str
    fraction: float | None = None
    error: float | None = None

    @classmethod
    def resolve(cls, column: str, state: str, host: list[float] | None) -> "Flux":
        name = column.strip().upper()
        if state not in ("auto", "corrected", "aperture", "unknown"):
            raise CaseError("Check flux correction state.")
        if "PDCSAP" in name:
            if state == "aperture":
                raise CaseError("PDCSAP already includes a crowding correction.")
            state = "corrected"
        if state == "auto":
            state = "aperture" if name in ("SAP_FLUX", "SAP") else "unknown"
        if host is None:
            return cls(state)
        if state != "aperture":
            raise CaseError("Host correction requires explicitly uncorrected aperture flux.")
        f, s = host
        if not 0 < f <= 1 or not 0 <= s < f:
            raise CaseError("Use a host fraction in (0,1] and a smaller nonnegative error.")
        return cls(state, f, s)

    def depth(self, value: float, error: float) -> Document:
        def units(d: float, s: float) -> Document:
            return dict(
                ppm=d,
                error_ppm=s,
                percent=d / 1e4,
                error_percent=s / 1e4,
                interval_ppm=[d - s, d + s],
            )

        result: Document = dict(input=units(value, error), host=None)
        if self.fraction is not None and self.error is not None:
            f = self.fraction
            host = units(value / f, math.hypot(error / f, value * self.error / f**2))
            host["physical"] = 0 < host["ppm"] <= 1e6
            result["host"] = host
        return result


def estimate(model: Fit, scale: float) -> tuple[float, float, Vector] | None:
    cov = model.covariance()
    if cov is None:
        return None
    cov *= scale**2
    mid = model.params[0]
    intercept, slope, depth = model.coef
    level = 1 + (intercept + slope * mid) / 1e6
    if level <= 0:
        return None
    grad = np.zeros(7)
    grad[2] = 1 / level
    grad[[0, 1, 3]] = -depth * np.array([1, mid, slope]) / (level**2 * 1e6)
    return float(depth / level), math.sqrt(float(grad @ cov @ grad)), cov


def contact_table(data: Data, day: float, model: Fit, cov: Vector, triangle: bool) -> Document:
    at, jac = edges(model.params)
    contact_cov = jac @ cov[3:, 3:] @ jac.T

    def interval(i: int, j: int) -> Document:
        var = contact_cov[i, i] + contact_cov[j, j] - 2 * contact_cov[i, j]
        return dict(hours=float(at[j] - at[i]), error_h=math.sqrt(max(0.0, var)))

    times = [
        dict(
            jd=jd(data, day + float(t) / 24),
            offset_h=float(t),
            error_h=math.sqrt(max(0.0, contact_cov[i, i])),
        )
        for i, t in enumerate(at)
    ]
    return dict(
        times=times,
        covariance_h2=contact_cov.tolist(),
        total=interval(0, 3),
        ingress=interval(0, 1),
        egress=interval(2, 3),
        flat=None if triangle else interval(1, 2),
        triangle=triangle,
    )


def measure_event(
    data: Data,
    day: float,
    cycle: int,
    width: float,
    run: tuple[int, int] | None,
    flux: Flux,
    lag: float | None,
) -> Document:
    out: Document = dict(
        cycle=cycle,
        expected=jd(data, day),
        day=day,
        status="gap",
        usable=False,
        contacts=None,
        depth=None,
        timing=None,
    )
    if run is None:
        return out
    a, b = np.searchsorted(data.time, [day - 2 * width / 24, day + 2 * width / 24])
    i, j = max(run[0], int(a)), min(run[1], int(b))
    if j - i < 12:
        return dict(out, status="insufficient samples", count=max(0, j - i))
    local = Samples(
        (data.time[i:j] - day) * 24,
        data.exposure[i:j] * 24,
        data.flux[i:j],
        1 / np.sqrt(data.weight[i:j]),
        width,
    )
    t, e = local.time, local.exposure
    base = symmetric(local)
    free = fit(local, base.params, asymmetric=True)
    triangle = fit(local, base.params, grazing=True)
    # Compare using unscaled photometric errors and a floor from the preferred fit.
    factor = noise(local, free)["factor"]
    asymmetric = free.converged and base.chi - free.chi > 9 * factor**2
    best = free if asymmetric else base
    grazing = triangle.converged and triangle.chi - best.chi <= 2 * factor**2
    if grazing:
        best = triangle
    s = noise(local, best)
    s["visit_lag"] = lag
    if lag is not None and abs(lag) >= 0.5:
        s["correlated"] = True
    model = local.flux - best.residual * local.sigma
    at = edges(best.params)[0]
    nleft = int(np.sum(t + e / 2 <= at[0]))
    nright = int(np.sum(t - e / 2 >= at[-1]))
    inside = int(np.sum(best.loss > 0.05))
    alternatives = rivals(local, best, triangle)
    details = symmetry(local, base, free, s["factor"])
    top = np.argsort(-abs(best.residual), kind="stable")[:5]
    out.update(
        start=i,
        count=j - i,
        model=model.tolist(),
        residuals=best.residual.tolist(),
        baseline=(model + best.coef[2] * best.loss).tolist(),
        largest=[i + int(k) for k in top],
        alternatives=alternatives,
        noise=s,
        support=[nleft, inside, nright],
        symmetry=details,
        fit=dict(
            parameters=best.params.tolist(),
            coef=best.coef.tolist(),
            chi2=best.chi,
            converged=best.converged,
            asymmetric=asymmetric and not grazing,
            limits_h=at.tolist(),
            triangle=grazing,
        ),
    )
    # Both the supplied interval and the fitted shape must have measured flanks.
    if (
        min(
            nleft, nright, int(np.sum(t + e / 2 <= -width / 2)), int(np.sum(t - e / 2 >= width / 2))
        )
        < 5
    ):
        return dict(out, status="incomplete baseline")
    if inside < 3:
        return dict(out, status="insufficient interior")
    mid, w, flat, skew = best.params
    if flat >= 0.979:
        return dict(out, status="unresolved contacts")
    if best.coef[2] <= 0:
        return dict(out, status="no positive loss")
    if (
        not best.converged
        or abs(mid) >= 0.499 * width
        or not 0.501 * width < w < 1.649 * width
        or abs(skew) >= 0.419
    ):
        return dict(out, status="fit at limit")
    result = estimate(best, s["factor"])
    if result is None:
        return dict(out, status="unresolved contacts")
    depth, error, cov = result
    if error <= 0 or not 0 < depth < 1e6 or depth / error < 3:
        return dict(out, status="weak or invalid fit")
    if any(
        r["kind"] in ("trend", "jump", "flare") and r["delta_chi2"] < 6 * s["factor"] ** 2
        for r in alternatives
    ):
        return dict(out, status="competing explanation")
    if s["correlated"]:
        return dict(out, status="correlated baseline")
    table = contact_table(data, day, best, cov, grazing)
    # Require actual samples on each ramp, not a timing error inherited by symmetry.
    for name, begin, end in [("ingress", at[0], at[1]), ("egress", at[2], at[3])]:
        overlap = (t + e / 2 > begin) & (t - e / 2 < end)
        if overlap.sum() < 2 or table[name]["error_h"] * 2 >= end - begin:
            return dict(out, status="unresolved contacts")
    if grazing or table["flat"]["hours"] <= 2 * table["flat"]["error_h"]:
        table["apex"] = table["times"][1] if grazing else None
        table["flat"] = None
        table["times"][1:3] = [None, None]
    offset = float(mid) / 24
    out.update(
        usable=True,
        status="measured" if table["flat"] else "no resolved flat",
        depth=flux.depth(depth, error),
        snr=depth / error,
        contacts=table,
        timing=dict(
            jd=jd(data, day + offset),
            day=day + offset,
            sigma_days=math.sqrt(cov[3, 3]) / 24,
            offset_min=float(mid) * 60,
        ),
        covariance=cov.tolist(),
    )
    return out


def series(data: Data, epoch: float, period: float, width: float, flux: Flux) -> list[Document]:
    start = math.ceil((-epoch - width / 48) / period)
    stop = math.floor((data.span - epoch + width / 48) / period)
    if stop - start >= 128:
        raise CaseError("Limit the clock to 128 cycles or shorten the observing span.")
    runs = segments(data)
    result = []
    blocked = [
        dict(center=epoch + k * period, width=2.7 * width / 24) for k in range(start, stop + 1)
    ]
    lags: dict[tuple[int, int], float | None] = {}
    for k in range(start, stop + 1):
        day = epoch + k * period
        run = max(
            runs,
            key=lambda pair: min(day - data.time[pair[0]], data.time[pair[1] - 1] - day),
            default=None,
        )
        if run and (
            data.time[run[0]] > day + width / 48 or data.time[run[1] - 1] < day - width / 48
        ):
            run = None
        if run is not None and run not in lags and run[1] - run[0] > 30:
            lags[run] = visit_lag(data, run, blocked)
        result.append(measure_event(data, day, k, width, run, flux, lags.get(run) if run else None))
    return result
