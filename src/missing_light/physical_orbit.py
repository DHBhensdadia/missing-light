"""Stellar propagation and a conditional photoeccentric experiment."""

import math

import numpy as np

from .activity import Vector
from .evidence import CaseError, Document
from .physical_fit import interval

# IAU B3 nominal conversions (equatorial terrestrial radius), SI.
GM_SUN = 1.3271244e20
R_SUN = 6.957e8
R_EARTH = 6.3781e6
L_SUN = 3.828e26
AU = 149597870700.0
G = 6.67430e-11
SIGMA = 5.670374419e-8


def semimajor(period: float, mass: Vector) -> Vector:
    return np.cbrt(GM_SUN * mass * (period * 86400 / (2 * math.pi)) ** 2)


def geometry(axis: Vector, k: Vector, e: float, omega: Vector) -> Vector:
    """Any contact, including a graze. Planet's periastron argument in radians."""
    if (
        not 0 <= e < 1
        or np.any((k <= 0) | (k >= 1) | (axis * (1 - e) <= 1 + k))
        or not np.all(np.isfinite(axis + k + omega))
    ):
        raise CaseError("Require a detached orbit and physical radius ratio.")
    return (1 + k) / axis * (1 + e * np.sin(omega)) / (1 - e * e)


def orientation_weight(probability: float, sampling: str, already_weighted: bool = False) -> float:
    if not 0 < probability <= 1 or sampling not in {"isotropic", "transiting"}:
        raise CaseError("Check orientation design and probability.")
    if already_weighted:
        raise CaseError("Do not apply an orientation weight twice.")
    return probability if sampling == "transiting" else 1.0


def _eccentric(
    speed: Vector, axis: Vector, k: Vector, impact: Vector, duty: Vector
) -> Document | None:
    # Restrict use to short events and detached, near-edge-on conjunctions.
    angles = np.arange(0, 360, 5)
    omega = np.radians(angles)
    rows = []
    for index in range(37):
        e = index / 40
        closest = axis * (1 - e)
        # Conservative across all angles. Do not lend support from a small
        # surviving tail of the external radius distribution.
        use = (closest > 1 + k) & (closest >= 3) & (impact / closest < 0.3) & (duty < 0.1)
        if use.mean() < 0.9:
            break
        lo, hi = np.quantile(speed[use], [0.025, 0.975])
        g = (1 + e * np.sin(omega)) / math.sqrt(1 - e * e)
        ok = (g >= lo) & (g <= hi)
        cone = geometry(axis[use, None], k[use, None], e, omega).mean(axis=0)
        rows.append(
            dict(
                e=e,
                omega_deg=angles[ok].tolist(),
                speed=[float(lo), float(hi)],
                probability=cone[ok].tolist(),
                support=float(use.mean()),
            )
        )
    if not rows:
        return None
    # Discrete compatibility, not a posterior or measured eccentricity.
    egrid = np.array([r["e"] for r in rows])
    mass = np.array([sum(r["probability"]) for r in rows])
    small = mass * np.exp(-egrid / 0.15)
    for idx, row in enumerate(rows):
        row.update(
            flat=float(mass[idx] / mass.sum()) if mass.sum() else None,
            low=float(small[idx] / small.sum()) if small.sum() else None,
        )
    return dict(
        rows=rows,
        compatible=bool(mass.sum()),
        flat_mean=float(np.average(egrid, weights=mass)) if mass.sum() else None,
        low_mean=float(np.average(egrid, weights=small)) if small.sum() else None,
    )


def _sample(rng: np.random.Generator, entry: Document | None, n: int) -> Vector | None:
    if not entry or entry["low"] is None or entry["high"] is None:
        return None
    # Equal mass on each half, condition on positive stellar quantities.
    m = entry["value"]

    def draw(count: int) -> Vector:
        x = rng.standard_normal(count)
        value: Vector = m + x * np.where(x < 0, m - entry["low"], entry["high"] - m)
        return value

    values = draw(n)
    while (bad := values <= 0).any():
        values[bad] = draw(int(bad.sum()))
    return values


def propagate(
    draws: Document, period: float, estimates: Document, albedos: list[float]
) -> Document:
    rng = np.random.default_rng(6427)
    k, b, axis = draws["k"], draws["b"], draws["axis"]
    n = len(k)
    density = 3 * math.pi * axis**3 / (G * (period * 86400) ** 2)
    out: Document = dict(
        circular_kg_m3=interval(density),
        inclination_deg=interval(np.degrees(np.arccos(b / axis))),
        warnings=[],
    )
    radius, mass, lum = (
        _sample(rng, estimates.get(field), n) for field in ("radius", "mass", "luminosity")
    )
    if radius is not None:
        out.update(radius_earth=interval(k * radius * R_SUN / R_EARTH))
    a = semimajor(period, mass) if mass is not None else None
    if a is not None:
        out.update(axis_au=interval(a / AU))
    solar_density = 3 * GM_SUN / (4 * math.pi * G * R_SUN**3)
    if radius is not None and mass is not None:
        rho = solar_density * mass / radius**3
        out["density_source"] = "mass and radius"
    else:
        supplied = _sample(rng, estimates.get("density"), n)
        if supplied is None:
            return out
        rho = solar_density * supplied
        out["density_source"] = "reported density"
    external = np.cbrt(G * rho * (period * 86400) ** 2 / (3 * math.pi))
    speed = axis / external
    out.update(stellar_kg_m3=interval(rho), speed=interval(speed))
    lo, hi = np.quantile(speed, [0.025, 0.975])
    if lo > 1 or hi < 1:
        out["warnings"].append("Circular and stellar densities disagree")
    keep = external > 1 + k
    out.update(detached_fraction=float(keep.mean()))
    if keep.mean() < 0.95:
        out["warnings"].append("Insufficient detached orbits")
        return out
    prob = geometry(external[keep], k[keep], 0, np.array(0.0))
    out.update(
        geometric_probability=interval(prob),
        orientation_weights={
            design: orientation_weight(float(prob.mean()), design)
            for design in ("isotropic", "transiting")
        },
        eccentric=_eccentric(speed, external, k, b, draws["hours"] / (24 * period)),
    )
    if lum is not None and a is not None:
        incident = lum[keep] * L_SUN / (4 * math.pi * a[keep] ** 2)
        out.update(
            flux_earth=interval(incident / (L_SUN / (4 * math.pi * AU**2))),
            equilibrium=[
                dict(
                    albedo=albedo, kelvin=interval((incident * (1 - albedo) / (4 * SIGMA)) ** 0.25)
                )
                for albedo in albedos
            ],
        )
    return out
