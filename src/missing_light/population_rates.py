"""Stratified occurrence under an explicitly conditioned injection design."""

import numpy as np

from .activity import Vector
from .evidence import CaseError, Document
from .physical_orbit import R_EARTH, R_SUN, semimajor
from .population_gap import control, interval, profile


def _locate(edges: Vector, x: float) -> int:
    return int(np.searchsorted(edges, x, side="right")) - 1


def _assign(
    plan: Document, radii: Vector, rng: np.random.Generator
) -> tuple[Vector, Vector, Vector, Document]:
    period = np.array(plan["period_days"])
    radius = np.array(plan["radius_earth"])
    n, m = len(period) - 1, len(radius) - 1
    groups = {g["name"]: i for i, g in enumerate(plan["groups"])}
    draws = plan["draws"]
    shape = (len(groups), n, m)
    primary = np.zeros(shape)
    mixture = np.zeros(shape)
    counts = np.zeros((*shape, draws))
    outside = np.zeros(draws)
    genuine = np.zeros(draws)
    for c in plan["candidates"]:
        i = _locate(period, c["period_days"])
        probability = c["reliability"]
        real = rng.random(draws) < probability
        genuine += real
        if not 0 <= i < n:
            outside += real
            continue
        choice = rng.random(draws)
        low = 0.0
        for k, h in enumerate(c["hosts"]):
            g = groups[h["group"]]
            j = _locate(radius, h["radius_earth"])
            if 0 <= j < m:
                if k == 0:
                    primary[g, i, j] += probability
                mixture[g, i, j] += probability * h["probability"]
            high = low + h["probability"] if k < len(c["hosts"]) - 1 else 1.0
            use = np.flatnonzero(real & (choice >= low) & (choice < high))
            low = high
            scale = radii[g, use] / plan["groups"][g]["radius_sun"]
            size = scale * h["radius_earth"] * rng.lognormal(0, h["error_log_sd"], len(use))
            bins = np.searchsorted(radius, size, side="right") - 1
            inside = (bins >= 0) & (bins < m)
            counts[g, i, bins[inside], use[inside]] += 1
            outside[use[~inside]] += 1
    return (
        primary,
        mixture,
        counts,
        dict(
            genuine=interval(genuine),
            outside=interval(outside),
            assigned=interval(genuine - outside),
            mean_assigned=float((genuine - outside).mean()),
            mean_outside=float(outside.mean()),
        ),
    )


def _geometry(period: Vector, radius: Vector, mass: Vector, star: Vector) -> Vector:
    """Exact mean of circular contact probability over a log-uniform cell."""
    corner = (star * R_SUN + radius[-1] * R_EARTH) / semimajor(period[0], mass)
    if np.any(corner >= 1) or np.any(radius[-1] * R_EARTH >= star * R_SUN):
        raise CaseError("The survey grid requires detached planets smaller than their hosts.")
    rmean = np.diff(radius) / np.diff(np.log(radius))
    # Integral of P^(-2/3) over d ln P.
    pmean = -1.5 * np.diff(period ** (-2 / 3)) / np.diff(np.log(period))
    return pmean[:, None, None] * (R_SUN * star + R_EARTH * rmean[:, None]) / semimajor(1.0, mass)


def _summary(rates: Vector, edges: Vector, index: int, counts: Vector) -> Document:
    widths = np.diff(edges)
    # Do not report a population contrast driven by the prior in an empty stratum.
    support = counts[:, :, index - 1 : index + 2].sum(axis=2).mean(axis=-1)
    return dict(
        profiles=[
            profile(row.T, widths, index, float(support[:, i].min())) for i, row in enumerate(rates)
        ],
        marginal=profile(rates.sum(axis=0).T, widths, index, float(support.sum(axis=1).min())),
    )


def estimate(plan: Document, seed: np.random.SeedSequence) -> Document:
    groups = plan["groups"]
    draws = plan["draws"]
    gap = plan["gap_index"]
    periods = np.array(plan["period_days"], dtype=float)
    radius = np.array(plan["radius_earth"], dtype=float)
    logs = np.log(radius)
    n, m = len(periods) - 1, len(radius) - 1
    stars, assign, calibration, poisson, forward = map(np.random.default_rng, seed.spawn(5))

    def sample(key: str) -> Vector:
        return np.array(
            [stars.lognormal(np.log(g[key + "_sun"]), g[key + "_log_sd"], draws) for g in groups]
        )

    radii = sample("radius")
    masses = sample("mass")
    primary, mixture, counts, allocation = _assign(plan, radii, assign)
    total = sum(g["eligible"] for g in groups)
    combined = np.zeros((n, m, draws))
    results = []
    for s, g in enumerate(groups):
        geometry = _geometry(periods, radius, masses[s], radii[s])
        rates = np.full_like(combined, np.nan)
        sensitivity = np.full_like(combined, np.nan)
        cells = []
        for i in range(n):
            for j in range(m):
                pair = g["recovery"][i * m + j]
                entry = counts[s, i, j]
                cell: Document = dict(
                    primary=float(primary[s, i, j]),
                    hosts=float(mixture[s, i, j]),
                    assigned=interval(entry),
                    mean_count=float(entry.mean()),
                    geometry=interval(geometry[i, j]),
                    rate=None,
                )
                cells.append(cell)
                if pair is None:
                    cell["reason"] = "No injections"
                elif pair[0] == 0:
                    cell["reason"] = "No recoveries"
                elif pair[1] < 20:
                    cell["reason"] = "Fewer than 20 injections"
                else:
                    k, t = pair
                    recovery = calibration.beta(k + 0.5, t - k + 0.5, draws)
                    sensitivity[i, j] = recovery
                    if g["conditioning"] == "given_transit":
                        sensitivity[i, j] *= geometry[i, j]
                    exposure = g["searched"] * sensitivity[i, j]
                    rates[i, j] = poisson.gamma(entry + 0.5) / exposure
                    cell.update(effective_stars=interval(exposure), rate=interval(rates[i, j]))
        combined += rates * (g["eligible"] / total)
        controls = [
            control(g, logs, gap, primary[s, i], row.T, forward)
            if np.all(np.isfinite(row))
            else dict(reason="Incomplete period coverage")
            for i, row in enumerate(sensitivity)
        ]
        results.append(
            dict(
                cells=cells,
                weight=g["eligible"] / total,
                controls=controls,
                **_summary(rates, logs, gap, counts[s : s + 1]),
            )
        )
    population = dict(
        cells=[
            dict(rate=interval(v))
            if np.all(np.isfinite(v))
            else dict(rate=None, reason="Incomplete stellar coverage")
            for v in combined.reshape(-1, draws)
        ],
        **_summary(combined, logs, gap, counts),
    )
    return dict(strata=results, population=population, allocation=allocation)
