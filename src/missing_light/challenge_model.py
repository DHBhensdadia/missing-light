"""Shared-aperture moments and finite physical scenario evidence."""

import math
from dataclasses import dataclass

import numpy as np

from .challenge_inputs import CELLS, FAMILIES, Study, Visit
from .evidence import Document
from .pixel_inputs import Array


def response(study: Study, visit: Visit, shift: float = 0) -> tuple[Array, Array]:
    """A magnitude change moves every fraction and the total light centre."""
    rates = visit.response[:, 0].copy()
    rates[study.calibration] *= 10 ** (-0.4 * shift * study.spec["sigma_mag"])
    fractions = rates / rates.sum()
    positions = visit.response[:, 1:]
    return fractions, fractions @ positions - positions


def simulate(study: Study, visit: Visit, shift: float = 0) -> Array:
    fractions, arms = response(study, visit, shift)
    hosts = [m.host for m in study.models]
    loss = fractions[hosts, None] * np.stack([m.losses for m in study.models])
    motion = 1000 * loss / (1 - loss)
    return np.concatenate(
        [(1e6 * loss)[:, :, None], motion[:, :, None] * arms[hosts, None, :]], axis=2
    )


def likelihood(grid: Array, y: Array, cov: Array, centroid: bool = False) -> tuple[Array, Array]:
    """Joint Gaussian log density in ppm and millipixels, or its motion marginal."""
    start = 1 if centroid else 0
    chol = np.linalg.cholesky(cov[start:, start:])
    white = (grid[:, :, start:] - y[start:]) @ np.linalg.inv(chol).T
    chi = np.sum(white**2, axis=2)
    normalizer = np.log(chol.diagonal()).sum() + 0.5 * (3 - start) * math.log(2 * math.pi)
    return -0.5 * chi - normalizer, chi


def _sum(logs: Array) -> float:
    peak = float(np.max(logs))
    if peak == -math.inf:
        return peak
    return peak + math.log(float(np.exp(logs - peak).sum()))


def normalize(values: Array) -> Array:
    scaled = np.exp(values - np.max(values))
    return np.asarray(scaled / scaled.sum(), dtype=float)


def priors(study: Study) -> Array:
    return np.array(
        [
            math.log(m.spec["prior"] * m.spec["constraint"]) if m.spec["constraint"] else -math.inf
            for m in study.models
        ]
    )


@dataclass(frozen=True)
class Fit:
    density: Array
    chi: Array
    log_mass: Array
    weights: Array
    posterior: Array

    def evidence(self) -> float:
        return _sum(self.log_mass)


def fit(study: Study, density: Array, chi: Array) -> Fit:
    # Centre within each scenario, including rivals with very small total mass.
    high = density.max(axis=1)
    relative = np.exp(density - high[:, None])
    mass = high + np.log(relative.mean(axis=1)) + priors(study)
    return Fit(density, chi, mass, relative / relative.sum(axis=1)[:, None], normalize(mass))


def conditional(study: Study, logs: Array, omit: str | None = None) -> float | None:
    use = np.array([m.spec["family"] != omit for m in study.models])
    planet = np.array([m.spec["family"] == "planet" for m in study.models])
    if not np.isfinite(logs[use & planet]).any() or not np.isfinite(logs[use & ~planet]).any():
        return None
    return float(normalize(logs[use])[~planet[use]].sum())


def ranking(study: Study, result: Fit, *, weak: bool = False, variable: bool = False) -> Document:
    models = study.models
    hosts = {}
    for i, name in enumerate(study.hosts):
        indices = [j for j, m in enumerate(models) if i == m.host and m.spec["constraint"]]
        if indices:
            hosts[name] = float(result.posterior[indices].sum())
    order = sorted(hosts, key=lambda k: -hosts[k])
    lead = order[0]
    primary = int(np.argmax(result.posterior))
    by_host = max(
        (j for j, m in enumerate(models) if m.spec["host"] == lead),
        key=lambda j: result.posterior[j],
    )
    peak = int(np.argmax(result.weights[by_host]))
    min_chi = float(result.chi[by_host, peak])
    nodes = float(1 / np.sum(result.weights[by_host] ** 2))
    # A prior alone must never identify a star when another host can match
    # the measured vector equally well.
    rival_chi = min(
        (
            float(result.chi[j].min())
            for j, m in enumerate(models)
            if m.spec["host"] != lead and m.spec["constraint"]
        ),
        default=None,
    )
    reason = (
        "weak training event"
        if weak
        else "incompatible fit"
        if min_chi > 16
        else "variable depth preferred"
        if variable
        else "grid too coarse"
        if nodes < 4
        else "single host modelled"
        if len(hosts) < 2
        else "unresolved"
        if hosts[lead] < 0.95 or (rival_chi is not None and rival_chi - min_chi < 4)
        else "supported within model"
    )
    active = {m.spec["family"] for m in models if m.spec["constraint"]}
    return dict(
        leader=lead,
        host_mass=hosts,
        primary=primary,
        model_mass=result.posterior.tolist(),
        status=reason,
        assignment=lead if reason == "supported within model" else None,
        best_chi2=min_chi,
        rival_chi2=rival_chi,
        effective_nodes=nodes,
        conditional_fp=conditional(study, result.log_mass),
        omitted=[x for x in FAMILIES if x not in active],
        unmodelled=[x for x in study.hosts if x not in hosts],
        inadequate_without=[
            family
            for family in FAMILIES
            if family != "planet"
            and family in active
            and not any(
                m.spec["family"] != family and m.spec["constraint"] and result.chi[i].min() <= 16
                for i, m in enumerate(models)
            )
        ],
        leave_out={
            x: conditional(study, result.log_mass, x)
            for x in FAMILIES
            if x != "planet" and x in active
        },
    )


def noise_check(y: Array, cov: Array, controls: Document | None = None) -> Document:
    """A local, fixed-clock noise diagnostic outside the astrophysical mixture."""
    from .reliability_search import tail as empirical

    q = float(y @ np.linalg.solve(cov, y))
    root = math.sqrt(max(0, q) / 2)
    tail = math.erfc(root) + 2 * root * math.exp(-(root**2)) / math.sqrt(math.pi)
    return dict(
        chi2=q,
        gaussian_null_tail=tail,
        depth_snr=float(y[0] / math.sqrt(cov[0, 0])),
        scope="fixed clock only",
        detector_controls=None
        if controls is None
        else dict(source=controls["source"], **empirical(controls["maxima"], q)),
    )


def predictive(grid: Array, weights: Array, cov: Array) -> Document:
    mean = weights @ grid
    centered = grid - mean
    covariance = cov + (centered.T * weights) @ centered
    return dict(
        mean=mean.tolist(),
        covariance=covariance.tolist(),
        sigma=np.sqrt(covariance.diagonal()).tolist(),
    )


def scores(early: Fit, late: Array) -> tuple[list[float], float]:
    # Compare density in the new observation alone conditional on the earlier
    # event. This avoids subtracting two large joint scores when a rival is faint.
    each = np.array([_sum(a + b) - _sum(a) for a, b in zip(early.density, late, strict=True)])
    return each.tolist(), _sum(early.log_mass + each) - early.evidence()


def variable_score(early: Fit, late: Array) -> float:
    fresh = np.array([_sum(row) - math.log(CELLS) for row in late])
    return _sum(early.log_mass + fresh) - early.evidence()
