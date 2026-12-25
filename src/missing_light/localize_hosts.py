"""Conditional host geometry and resolved time-series comparisons."""

import math
from decimal import Decimal

import numpy as np

from .evidence import CaseError, Document, decimal_days, fields, text
from .physical_orbit import R_EARTH, R_SUN, G
from .pixel_inputs import Array, bounded, image
from .reference import day, rows, star
from .signal_links import uncertainty
from .targets import _distance, position


def _limits(a: Array) -> list[float]:
    return [float(x) for x in np.percentile(a, [2.5, 50, 97.5])]


def geometry(stars: list[Document], cfg: Document, hours: float, seed: int) -> list[Document]:
    """Vary host properties with the measured aperture depth held fixed."""
    props = {}
    names = {a["id"] for a in stars}
    for row in rows(cfg["hosts"], "host assumptions"):
        h = fields(row, {"id", "radius_solar", "radius_error", "density_kg_m3", "density_error"})
        key = star(h["id"])
        if key in props or key not in names:
            raise CaseError("Match each physical host to one catalogue star.")
        radius = bounded(h["radius_solar"], "radius", 0.001, 1000)
        rho = bounded(h["density_kg_m3"], "density", 1e-5, 1e10)
        props[key] = (
            radius,
            bounded(h["radius_error"], "radius error", 0, radius),
            rho,
            bounded(h["density_error"], "density error", 0, rho),
        )
    impact = bounded(cfg["impact"], "impact", 0, 1)
    uncertainty_min = bounded(cfg["duration_error_min"], "duration error", 0, hours * 30)
    period = cfg["period_days"]
    rng = np.random.default_rng(seed)
    # The same quantiles are used for every host to make comparisons stable.
    z, r, m, d = rng.standard_normal((4, 2048))
    duration = hours + uncertainty_min * d / 60
    result = []
    for a in stars:
        loss = a["budgets"][0]["required"] if a["budgets"] else None
        out: Document = dict(
            id=a["id"],
            required=loss,
            state="missing stellar inputs" if loss else "loss unavailable",
            valid=0,
        )
        result.append(out)
        if loss and loss[0] > 1:
            out["state"] = "exceeds full loss"
            continue
        if not loss or loss[1] <= 0:
            out["state"] = "no positive loss" if loss else "loss unavailable"
            continue
        if a["id"] not in props:
            continue
        radius, dr, rho, ds = props[a["id"]]
        rad = radius + dr * r
        density = rho + ds * m
        low, mid, high = loss
        fraction = mid + z * np.where(z > 0, high - mid, mid - low) / 1.96
        k = np.sqrt(np.maximum(fraction, 0))
        physical = (
            (rad > 0)
            & (density > 0)
            & (k > 0)
            & (k < 1)
            & (impact + k <= 1)
            & (duration > 0)
            & (duration < period * 12)
        )
        count = int(physical.sum())
        out.update(valid=count, inputs=[radius, dr, rho, ds], state="geometry unsupported")
        if count < 128:
            continue
        kval = k[physical]
        chord = (1 + kval) ** 2 - impact**2
        axis2 = impact**2 + chord / np.sin(np.pi * duration[physical] / (period * 24)) ** 2
        inferred = 3 * np.pi * axis2**1.5 / (G * (period * 86400) ** 2)
        ratios = _limits(inferred / density[physical])
        out.update(
            radius_earth=_limits(kval * rad[physical] * R_SUN / R_EARTH),
            circular_density=_limits(inferred),
            density_ratio=ratios,
            state="density overlap" if ratios[0] <= 1 <= ratios[-1] else "density tension",
        )
    return result


def _fit(t: Array, y: Array, err: Array, duration: float, exp: Array) -> Document | None:
    # With both shoulders covered, fit a floating baseline
    # and a box averaged over each exposure. Retain every tested offset.
    grid = []
    w = err**-2
    mean = np.average(y, weights=w)
    for scale in (0.5, 0.75, 1.0, 1.25, 1.5):
        half = duration * scale / 2
        for f in np.linspace(-0.75, 0.75, 31):
            offset = f * duration
            x = t - offset
            overlap = (
                np.maximum(0, np.minimum(x + exp / 2, half) - np.maximum(x - exp / 2, -half)) / exp
            )
            if (overlap > 0.5).sum() < 3 or (overlap < 0.05).sum() < 5:
                continue
            center = np.average(overlap, weights=w)
            var = np.sum(w * (overlap - center) ** 2)
            if var <= 0:
                continue
            loss = np.sum(w * (overlap - center) * (mean - y)) / var
            level = mean + loss * center
            if level <= 0:
                continue
            scatter = np.sum(w * (y - level + loss * overlap) ** 2) / (len(y) - 2)
            error = np.sqrt(max(1.0, scatter) / var)
            # The fitted level shares noise with the loss. In the centered
            # basis the weighted mean and slope are uncorrelated.
            depth = loss / level
            fractional_error = (
                np.sqrt(max(1.0, scatter) * ((1 - depth * center) ** 2 / var + depth**2 / w.sum()))
                / level
            )
            grid.append(
                dict(
                    offset_h=float(offset),
                    width_h=2 * half,
                    depth=float(depth),
                    error=float(fractional_error),
                    score=float(loss / error),
                    gain=float(max(0.0, loss) ** 2 * var),
                )
            )
    if not grid:
        return None
    best = max(grid, key=lambda entry: entry["gain"])
    return dict(best=best, grid=grid)


def ground(
    records: object, stars: list[Document], clock: Document, mid: str, duration: float
) -> list[Document]:
    """Compare a known clock with resolved, independently identified photometry."""
    targets = {a["id"]: a for a in stars}
    studies = []
    seen = set()
    total = 0
    for item in rows(records, "ground series"):
        curve = fields(
            item,
            {
                "id",
                "source",
                "captured",
                "band",
                "scale",
                "scale_error",
                "ra",
                "dec",
                "resolution_arcsec",
                "clock",
                "samples",
            },
        )
        key = star(curve["id"])
        source = text(curve["source"], "survey reference")
        band = text(curve["band"], "survey band", 40)
        day(curve["captured"])
        if key not in targets or (key, source, band) in seen or curve["clock"] != "BJD_TDB":
            raise CaseError("Supply unique resolved star, survey and band series in BJD_TDB.")
        seen.add((key, source, band))
        target = targets[key]
        resolution = bounded(curve["resolution_arcsec"], "resolution", 0.01, 300)
        pointing = position(curve["ra"], curve["dec"])
        distance = _distance(pointing, target["position"])
        other = min(
            (_distance(pointing, a["position"]) for a in stars if a["id"] != key), default=math.inf
        )
        scale = curve["scale"]
        if scale is not None:
            scale = bounded(scale, "band depth scale", 0.001, 100)
            bounded(curve["scale_error"], "band scale error", 0, 100)
        elif curve["scale_error"] is not None:
            raise CaseError("Supply a band scale before its uncertainty.")
        samples = rows(curve["samples"], "resolved photometry")
        total += len(samples)
        if not samples or total > 40000 or len(seen) > 48:
            raise CaseError("Supply up to 48 nonempty series and 40000 samples in total.")
        times = []
        last = Decimal(0)
        origin = Decimal(mid)
        for point in samples:
            if not isinstance(point, list) or len(point) != 4:
                raise CaseError("Expected [BJD_TDB, relative flux, uncertainty, seconds].")
            date = Decimal(decimal_days(point[0], "resolved midpoint"))
            if date <= last or abs(date - origin) > 36525:
                raise CaseError("Use increasing barycentric midpoints within 100 years.")
            last = date
            day_offset = float(date - origin)
            k = round(day_offset / clock["period_days"])
            phase = (day_offset - k * clock["period_days"]) * 24
            error = uncertainty(clock, k) / 60
            times.append(
                [
                    phase,
                    bounded(point[1], "relative flux", -10, 10),
                    bounded(point[2], "flux error", 1e-9, 10),
                    bounded(point[3], "exposure seconds", 0.001, 86400) / 3600,
                    k,
                    error,
                ]
            )
        t, y, e, exp, cycle, sigma = np.array(times).T
        window = abs(t) <= min(2.5 * duration, 12 * clock["period_days"])
        inside = abs(t) <= duration / 2
        left = window & (t <= -0.8 * duration)
        right = window & (t >= 0.8 * duration)
        counts = np.histogram(t / (clock["period_days"] * 24), bins=40, range=(-0.5, 0.5))[0]
        out: Document = dict(
            id=key,
            source=source,
            band=band,
            captured=curve["captured"],
            samples=len(t),
            in_event=int(inside.sum()),
            left=int(left.sum()),
            right=int(right.sum()),
            covered_cycles=len(np.unique(cycle[inside])),
            phase_bins=counts.tolist(),
            resolution=resolution,
            offset_arcsec=distance,
            phase_h=image(t[window]),
            flux=image(y[window]),
            errors=image(e[window]),
            exposure_h=image(exp[window]),
            position_deg=list(pointing),
            cycle=image(cycle[window]),
            time_error_h=image(sigma[window]),
            scale=scale,
            scale_error=curve["scale_error"],
            status="insufficient coverage",
        )
        studies.append(out)
        if distance > resolution / 2 or other <= resolution or target["motion_missing"]:
            out["status"] = "unresolved position"
            continue
        if min(inside.sum(), left.sum(), right.sum()) < 3:
            continue
        timing = float(sigma[window].max())
        if timing > duration / 4 or exp[window].max() > duration / 2:
            out["status"] = "timing too broad"
            continue
        fit = _fit(t[window], y[window], e[window], duration, exp[window])
        if fit is None:
            continue
        out.update(fit)
        b = fit["best"]
        out["precision"] = b["error"]
        out["time_ok"] = bool(abs(b["offset_h"]) <= 0.1 * duration + 2 * timing)
        out["width_ok"] = bool(
            abs(b["width_h"] - duration) <= 0.26 * duration + 2 * clock["duration_error_min"] / 60
        )
        loss = target["budgets"][0]["required"] if target["budgets"] else None
        # A few interior samples can fit very different clocks equally well.
        tied = [a for a in fit["grid"] if a["gain"] >= b["gain"] - 1]
        ambiguous = (
            max(a["offset_h"] for a in tied) - min(a["offset_h"] for a in tied) > 0.25 * duration
            or max(a["width_h"] for a in tied) - min(a["width_h"] for a in tied) > 0.26 * duration
        )
        out["ambiguous"] = ambiguous
        if b["score"] < 5:
            out["status"] = "no clear dip"
        elif ambiguous:
            out["status"] = "ambiguous sampling"
        elif not (out["time_ok"] and out["width_ok"]):
            out["status"] = "timing or width differs"
        elif not loss or scale is None or loss[0] <= 0 or loss[2] > 1:
            out["status"] = "depth not comparable"
        else:
            expected = loss[1] * scale
            err = math.hypot(
                b["error"], abs(loss[1]) * curve["scale_error"], (loss[2] - loss[0]) * scale / 3.92
            )
            out.update(
                expected=expected,
                combined_error=err,
                status="compatible dip"
                if abs(b["depth"] - expected) <= 3 * err
                else "depth differs",
            )
    return studies
