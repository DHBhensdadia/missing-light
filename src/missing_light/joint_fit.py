"""Profile the linear terms, refine each admissible discrete orbit and keep its evidence."""

from dataclasses import dataclass
from decimal import Decimal
from math import acos, ceil, degrees, floor, pi, radians, sqrt
from pathlib import Path

import numpy as np

from .activity import Vector
from .evidence import CaseError, Document, fields, text
from .joint_imaging import imaging
from .joint_light import Visit, collect, colours
from .joint_orbit import DAY, GM_EARTH, Orbit
from .joint_spectra import Spectra
from .night_clock import bounded, items
from .physical_orbit import GM_SUN, R_SUN

# Endpoint corrections in minutes, radius ratio, conjunction impact and scaled axis.
STEP = np.diag([0.001, 0.001, 1e-6, 1e-5, 1e-4])


@dataclass
class Problem:
    orbit: Orbit
    visits: list[Visit]
    spectra: Spectra
    numbers: list[int]
    tolerance: float
    bounds: tuple[float, float]

    def valid(self, x: Vector) -> bool:
        orb = self.orbit
        if not (
            0.0001 < x[2] < 0.9
            and 0 <= x[3] < 1 + x[2]
            and 1 + x[2] < x[4] * (1 - orb.eccentricity)
            and x[4] < 5000
        ):
            return False
        return bool(
            max(abs(x[:2])) <= self.tolerance
            and orb.cosine(x) < 1
            and self.bounds[0] <= orb.period(x) <= self.bounds[1]
        )

    def residual(self, x: Vector) -> Vector:
        rows = [v.solve(v.profile(self.orbit, x))[0] for v in self.visits]
        return np.concatenate([*rows, self.spectra.fit(self.orbit, x)[0]])

    def jacobian(self, x: Vector) -> Vector:
        return np.column_stack(
            [(self.residual(x + h) - self.residual(x - h)) / (2 * h[i]) for i, h in enumerate(STEP)]
        )

    def optimize(self, start: Vector) -> tuple[float, Vector, bool]:
        x = start.copy()
        r = self.residual(x)
        score = float(r @ r)
        damping = 0.01
        for _ in range(36):
            j = self.jacobian(x)
            normal = j.T @ j
            grad = j.T @ r
            scale = np.diag(np.maximum(1e-12, np.diag(normal)))
            for _ in range(14):
                change = np.linalg.solve(normal + damping * scale, -grad)
                trial = x + change
                trial[:2] = np.clip(trial[:2], -self.tolerance, self.tolerance)
                trial[3] = abs(trial[3])
                if self.valid(trial):
                    r1 = self.residual(trial)
                    new = float(r1 @ r1)
                    if new <= score:
                        x, r = trial, r1
                        if score - new < 1e-7 * (1 + new) and damping < 100:
                            return new, x, True
                        score = new
                        damping = max(1e-9, damping / 4)
                        break
                damping *= 6
            else:
                break
        return score, x, False

    def solve(self, plan: Document, origin: Decimal) -> Document | None:
        orb = self.orbit
        seed = plan["initial"]
        k, b, a = seed["radius_ratio"], seed["impact"], seed["scaled_axis"]
        p = np.clip(orb.span / orb.cycles, *self.bounds)
        dt = (p * orb.cycles - orb.span) / 2
        other = 0.25 if b > 0.5 else 0.72
        results = []
        for impact in (b, other):
            axis = a * sqrt(((1 + k) ** 2 - impact**2) / ((1 + k) ** 2 - b**2))
            start = np.array([-dt, dt, k, impact, axis])
            if self.valid(start):
                results.append(self.optimize(start))
        if not results:
            return None
        chi, x, ok = min(results, key=lambda v: v[0])
        flags = []
        if not ok:
            flags.append("Local fit did not settle")
        if x[3] + x[2] >= 1:
            flags.append("Grazing geometry")
        if max(abs(x[:2])) > 0.99 * self.tolerance:
            flags.append("Clock at search boundary")
        jac = self.jacobian(x)
        scale = np.maximum(np.linalg.norm(jac, axis=0), 1e-14)
        grid = jac / scale
        identified = np.linalg.cond(grid) < 1e6 and min(scale) > 1e-9
        if not identified:
            flags.append("Weakly identified geometry")
        cov = np.linalg.pinv(grid.T @ grid, rcond=1e-12) / np.outer(scale, scale)
        flux = [v.inspect(orb, x, n) for v, n in zip(self.visits, self.numbers, strict=True)]
        chroma = colours(flux)
        for v in flux:
            flags.extend(v["flags"])
            if abs(v["shift_min"]) > self.tolerance:
                flags.append("Visit outside timing tolerance")
        flags.extend(chroma["flags"])
        df = len(jac) - 5 - 3 * len(flux) - self.spectra.rank - int(bool(self.spectra.rows))
        if df <= 0 or chi > 2.5 * df:
            flags.append("Joint residual tension")
        cov *= max(1.0, chi / max(1, df))
        errors = np.sqrt(np.maximum(0, np.diag(cov)))
        slope = np.array([-1.0, 1.0, 0.0, 0.0, 0.0]) / orb.cycles
        period_sigma = sqrt(max(0.0, float(slope @ cov @ slope)))
        if errors[2] > 0.2 * x[2] or errors[4] > 0.25 * x[4] or errors[3] > 0.3:
            flags.append("Broad transit uncertainty")
        if min(orb.period(x) - self.bounds[0], self.bounds[1] - orb.period(x)) < 2 * period_sigma:
            flags.append("Period at search boundary")
        grad = np.array(
            [
                (self.spectra.fit(orb, x + h)[1] - self.spectra.fit(orb, x - h)[1]) / (2 * h[i])
                for i, h in enumerate(STEP)
            ]
        )
        velocity = self.spectra.inspect(orb, x, sqrt(max(0.0, float(grad @ cov @ grad))))
        flags.extend(velocity["flags"])
        if not (identified and ok):
            velocity["error_ms"] = None
        star = plan["star"]
        if star is None or not star["host_verified"]:
            flags.append("Host parameters or identification missing")
        return dict(
            cycles=orb.cycles,
            e=orb.eccentricity,
            omega_deg=degrees(orb.omega),
            chi2=chi,
            dof=df,
            converged=ok,
            epoch=format(origin + Decimal(str(x[0])) / DAY, ".13f"),
            period_days=orb.period(x) / DAY,
            period_error_days=period_sigma / DAY if ok and identified else None,
            inclination_deg=degrees(acos(orb.cosine(x))),
            radius_ratio=float(x[2]),
            impact=float(x[3]),
            scaled_axis=float(x[4]),
            parameters=x.tolist(),
            errors=errors.tolist() if ok and identified else [None] * 5,
            covariance=cov.tolist() if ok and identified else None,
            velocity_slope=grad.tolist(),
            starts=[r[0] for r in results],
            visits=flux,
            colours=chroma,
            velocity=velocity,
            flags=list(dict.fromkeys(flags)),
        )


def derive(best: Document, span: float, star: Document, flags: list[str]) -> Document | None:
    """Propagate correlated geometry and orbital amplitude plus independent stellar errors."""
    orbit = Orbit(best["cycles"], span, best["e"], radians(best["omega_deg"]))
    x = np.array(best["parameters"])
    rv = best["velocity"]
    k = rv["amplitude_ms"]
    cov = np.array(best["covariance"])
    gradient = np.array(best["velocity_slope"])

    def values(point: Vector, amp: float, s: Document) -> Vector:
        out = orbit.quantities(point, amp, s)
        gm = s["mass_sun"] * GM_SUN + out[0] * GM_EARTH
        axis = np.cbrt(gm * (orbit.period(point) * 60 / (2 * pi)) ** 2) / (R_SUN * s["radius_sun"])
        return np.append(out, point[4] - axis)

    result = values(x, k, star)
    jac = np.column_stack(
        [
            (values(x + h, k + h @ gradient, star) - values(x - h, k - h @ gradient, star))
            / (2 * h[i])
            for i, h in enumerate(STEP)
        ]
    )
    variance = jac @ cov @ jac.T
    delta = (values(x, k * 1.00001, star) - values(x, k * 0.99999, star)) / (2e-5 * k)
    variance += np.outer(delta, delta) * rv["fixed_error_ms"] ** 2
    for what in ("mass", "radius"):
        key = what + "_sun"
        v = star[key]
        a = values(x, k, dict(star, **{key: v * 1.00001}))
        b = values(x, k, dict(star, **{key: v * 0.99999}))
        d = (a - b) / (2e-5 * v)
        variance += np.outer(d, d) * star[what + "_sigma"] ** 2
    error = np.sqrt(np.maximum(0, np.diag(variance)))
    if abs(result[3]) > 4 * error[3]:
        flags.append("Stellar scale inconsistent with orbit")
    if max(error[:3] / result[:3]) > 0.5:
        flags.append("Broad physical uncertainty")
    if flags:
        return None
    return dict(
        mass_earth=result[0],
        radius_earth=result[1],
        density_g_cm3=result[2],
        errors=error[:3].tolist(),
        covariance=variance[:3, :3].tolist(),
        axis_difference=result[3],
        axis_error=error[3],
    )


def validate(raw: object) -> Document:
    p = fields(
        raw,
        {
            "format",
            "target",
            "kind",
            "clock",
            "star",
            "visits",
            "instruments",
            "imaging",
            "period_days",
            "tolerance_min",
            "initial",
            "orbits",
            "binary_span_ms",
        },
    )
    if (
        p["format"] != "joint/1"
        or p["clock"] != "BJD_TDB"
        or p["kind"] not in ("observation", "simulation")
    ):
        raise CaseError("Require joint/1, declared origin and confirmed BJD_TDB.")
    text(p["target"], "target", 120)
    low, high = [
        bounded(v, "period", 0.1, 10000) for v in items(p["period_days"], "period range", 2, 2)
    ]
    if high <= low:
        raise CaseError("Specify an increasing period range.")
    bounded(p["tolerance_min"], "timing tolerance", 0.01, min(720, low * DAY * 0.2))
    bounded(p["binary_span_ms"], "binary warning threshold", 10, 1e6)
    seed = fields(p["initial"], {"impact", "radius_ratio", "scaled_axis"})
    k = bounded(seed["radius_ratio"], "radius ratio", 0.0002, 0.89)
    bounded(seed["impact"], "impact", 0, 1 + k - 0.0001)
    bounded(seed["scaled_axis"], "scaled axis", 1 + k, 4999)
    if p["star"] is not None:
        s = fields(
            p["star"],
            {
                "spectral_type",
                "logg",
                "host_verified",
                "mass_sun",
                "radius_sun",
                "mass_sigma",
                "radius_sigma",
                "source",
            },
        )
        text(s["spectral_type"], "classification", 64)
        text(s["source"], "stellar evidence", 160)
        if type(s["host_verified"]) is not bool:
            raise CaseError("Confirm the host explicitly.")
        for key in ("mass", "radius"):
            centre = bounded(s[key + "_sun"], key, 0.01, 100)
            bounded(s[key + "_sigma"], key + " error", 1e-7, centre)
        if s["logg"] is not None:
            g, d = items(s["logg"], "spectroscopic gravity and uncertainty", 2, 2)
            bounded(g, "log g", -1, 7)
            bounded(d, "log g uncertainty", 0.001, 3)
    shapes = set()
    for option in items(p["orbits"], "orbital alternatives", 1, 12):
        pair = items(option, "eccentricity and planet argument in degrees", 2, 2)
        e = bounded(pair[0], "eccentricity", 0, 0.65)
        w = bounded(pair[1], "argument", 0, 359.999999)
        if (not e and w) or (e, w) in shapes:
            raise CaseError("Use distinct alternatives and [0,0] for circular.")
        shapes.add((e, w))
    return p


def analyze(raw: object, path: Path) -> Document:
    plan = validate(raw)
    contrast = imaging(plan["imaging"])
    if contrast and plan["imaging"]["target"] != plan["target"]:
        raise CaseError("Match the imaging target.")
    visits, origin = collect(plan, path)
    spectra = Spectra(plan, origin)
    span = visits[-1].start
    tol = plan["tolerance_min"]
    bounds = plan["period_days"][0] * DAY, plan["period_days"][1] * DAY
    if any(max(abs(v.t)) + tol >= bounds[0] / 2 for v in visits):
        raise CaseError("Limit each window to one event.")
    first = max(1, ceil((span - 2 * tol) / bounds[1]))
    last = floor((span + 2 * tol) / bounds[0])
    if (last - first + 1) * len(plan["orbits"]) > 32:
        raise CaseError("Narrow the period range to at most 32 discrete fits.")
    candidates = []
    skipped = []
    for n in range(first, last + 1):
        cycles = [round(v.start * n / span) for v in visits]
        if any(abs(v.start - i * span / n) > 2 * tol for v, i in zip(visits, cycles, strict=True)):
            skipped.append(dict(cycles=n, reason="Intermediate time outside tolerance"))
            continue
        for e, w in plan["orbits"]:
            orbit = Orbit(n, span, e, radians(w))
            problem = Problem(orbit, visits, spectra, cycles, tol, bounds)
            row = problem.solve(plan, origin)
            if row is None:
                skipped.append(
                    dict(cycles=n, e=e, omega_deg=w, reason="Infeasible starting geometry")
                )
            else:
                candidates.append(row)
    if not candidates:
        raise CaseError("No compatible orbit. Recheck visits, initial geometry and period bounds.")
    candidates.sort(key=lambda s: s["chi2"])
    best = candidates[0]
    for c in candidates:
        c["delta"] = c["chi2"] - best["chi2"]
    flags = best["flags"].copy()
    if any(r["delta"] <= 9 for r in candidates[1:]):
        flags.append("Competing orbital solutions")
    if any(r["reason"] == "Infeasible starting geometry" for r in skipped) or any(
        not r["converged"] for r in candidates[1:]
    ):
        flags.append("Incomplete orbit search")
    star = plan["star"]
    gravity = None
    if star:
        g = float(np.log10(100 * GM_SUN * star["mass_sun"] / (R_SUN * star["radius_sun"]) ** 2))
        err = float(
            np.hypot(
                star["mass_sigma"] / star["mass_sun"], 2 * star["radius_sigma"] / star["radius_sun"]
            )
            / np.log(10)
        )
        val = star["logg"]
        z = (val[0] - g) / float(np.hypot(err, val[1])) if val else None
        gravity = dict(predicted=g, error=err, z=z)
        if z is not None and abs(z) >= 4:
            flags.append("Spectroscopic gravity tension")
    physical = None if flags else derive(best, span, plan["star"], flags)
    return dict(
        fits=candidates,
        skipped=skipped,
        flags=flags,
        physical=physical,
        imaging=contrast,
        gravity=gravity,
        tables=[v.table for v in visits],
    )
