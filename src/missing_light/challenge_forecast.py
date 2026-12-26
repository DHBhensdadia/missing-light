"""Freeze rival simulations, score an independent visit and test calibration."""

import math

import numpy as np

from .challenge_inputs import CELLS, Study, Visit
from .challenge_model import (
    Fit,
    _conditional_ranking,
    conditional,
    fit,
    likelihood,
    noise_check,
    predictive,
    priors,
    ranking,
    response,
    scores,
    simulate,
    variable_score,
)
from .evidence import Document
from .pixel_inputs import Array


def sensitivity(study: Study, visits: list[tuple[Visit, Array]]) -> Document:
    """Closest sampled change in the leading scenario along a common flux path."""

    def evaluate(x: float) -> tuple[int, Array]:
        joint = np.zeros((len(study.models), CELLS))
        for visit, y in visits:
            density, _ = likelihood(simulate(study, visit, x), y, visit.covariance)
            joint += density
        mass = fit(study, joint, np.zeros_like(joint)).log_mass
        return int(np.argmax(mass)), mass

    best, logs = evaluate(0)
    out: Document = dict(
        star=study.spec["calibration"],
        sigma_mag=study.spec["sigma_mag"],
        primary=best,
        limit=3.0,
        step=0.05,
        curve=[],
        change=None,
        status="no sampled reversal",
    )
    competitors = np.arange(len(logs)) != best
    if not np.isfinite(logs[competitors]).any():
        out["status"] = "no active rival"
        return out

    def margin(values: Array) -> float:
        return float(values[best] - values[competitors].max())

    out["log_margin"] = margin(logs)
    if margin(logs) < 1e-9:
        out["status"] = "tied at baseline"
        return out
    results = []
    for sign in (-1, 1):
        found = False
        for i in range(1, 61):
            x = sign * i * 0.05
            winner, values = evaluate(x)
            out["curve"].append([x, margin(values), winner])
            if found or winner == best:
                continue
            found = True
            left, right = x - sign * 0.05, x
            for _ in range(20):
                mid = (left + right) / 2
                if evaluate(mid)[0] == best:
                    left = mid
                else:
                    right = mid
            winner, values = evaluate(right)
            results.append(
                dict(
                    sigma=right,
                    delta_mag=right * study.spec["sigma_mag"],
                    bracket=[left, right],
                    winner=winner,
                    log_margin=margin(values),
                    fractions=[response(study, v, right)[0].tolist() for v, _ in visits],
                )
            )
    if results:
        out.update(status="reversal", change=min(results, key=lambda r: abs(r["sigma"])))
    return out


def _contrast(a: Document, b: Document, cov: Array) -> Document:
    delta = np.array(a["mean"]) - b["mean"]
    # Compare mean predictions for the SAME future measurement. Count its
    # observational variance once, plus both parameter spreads.
    joint = np.array(a["covariance"]) + b["covariance"] - cov
    return dict(
        distance=math.sqrt(max(0.0, float(delta @ np.linalg.solve(joint, delta)))),
        depth_gap_ppm=abs(float(delta[0])),
        component_sigma=(delta / np.sqrt(joint.diagonal())).tolist(),
    )


def training(study: Study, centroid: bool = False) -> Fit:
    v = study.training
    assert v.observed is not None
    return fit(study, *likelihood(simulate(study, v), v.observed, v.covariance, centroid))


def freeze(study: Study, key: str) -> Document:
    train = study.training
    y = train.observed
    assert y is not None
    early = training(study)
    noise = noise_check(y, train.covariance, study.spec["controls"])
    rank = ranking(study, early, weak=noise["depth_snr"] < 3)
    baseline = ranking(study, training(study, True), motion_only=True)
    active = sorted(
        (i for i, m in enumerate(study.models) if m.spec["constraint"]),
        key=lambda i: -early.log_mass[i],
    )
    top = active[0]
    rival = active[1] if len(active) > 1 else None
    models = []
    first = simulate(study, train)
    original, _ = response(study, train)
    for j, m in enumerate(study.models):
        idx = int(np.argmax(early.weights[j]))
        models.append(
            dict(
                **m.spec,
                k=float(m.radius[idx]),
                intrinsic=float(m.losses[idx]),
                training_fit=first[j, idx].tolist(),
                min_chi2=float(early.chi[j, idx]),
                area_nodes=float(1 / np.sum(early.weights[j] ** 2)),
            )
        )
    designs = []
    for v in study.designs:
        grid = simulate(study, v)
        fractions, arms = response(study, v)
        predictions = []
        for j, m in enumerate(study.models):
            pred = predictive(grid[j], early.weights[j], v.covariance)
            pred.update(
                fraction=float(fractions[m.host]),
                lever=arms[m.host].tolist(),
                transfer=float(fractions[m.host] / original[m.host])
                if original[m.host] > 0
                else None,
            )
            predictions.append(pred)
        pairs = []
        for index, a in enumerate(active):
            for b in active[index + 1 :]:
                pairs.append(
                    dict(
                        first=a, second=b, **_contrast(predictions[a], predictions[b], v.covariance)
                    )
                )
        changed = bool(np.max(abs(fractions - original)) > 1e-8)
        designs.append(
            dict(
                **v.identity,
                predictions=predictions,
                pairs=pairs,
                fractions=fractions.tolist(),
                covariance=v.covariance.tolist(),
                changed=changed,
                leverage="equivalent light fractions"
                if not changed
                else "no active rival"
                if not pairs
                else "weak separation"
                if pairs[0]["distance"] < 2
                else "separated predictions",
            )
        )
    best = (
        max(range(len(designs)), key=lambda i: designs[i]["pairs"][0]["distance"])
        if rival is not None
        else None
    )
    return dict(
        version="host-forecast/2",
        study=key,
        target=study.spec["target"],
        band=study.spec["band"],
        source=study.spec["source"],
        simulated=study.spec["simulated"],
        period_days=study.spec["period_days"],
        hosts=study.hosts,
        nodes=CELLS,
        models=models,
        training=dict(
            **train.identity,
            observed=y.tolist(),
            fractions=original.tolist(),
            covariance=train.covariance.tolist(),
        ),
        prior_fp=conditional(study, priors(study)),
        noise=noise,
        ranking=rank,
        centroid_only=baseline,
        primary=top,
        rival=rival,
        best_design=best,
        designs=designs,
        sensitivity=sensitivity(study, [(train, y)]),
    )


def matches_previous(study: Study, current: Document, saved: bytes) -> bool:
    """Reproduce archived decision fields solely for byte-exact verification."""
    from .evidence import encode

    old = dict(
        current,
        version="host-forecast/1",
        ranking=_conditional_ranking(
            study, training(study), weak=current["noise"]["depth_snr"] < 3
        ),
        centroid_only=_conditional_ranking(study, training(study, True)),
    )
    return saved == encode(old).encode()


def score(study: Study, index: int, y: Array | None, source: str, key: str) -> Document:
    v = study.designs[index]
    out: Document = dict(
        index=index,
        visit=v.identity["visit"],
        source=source,
        digest=key,
        status="no usable measurement",
        observed=None,
    )
    if y is None:
        return out
    early = training(study)
    grid = simulate(study, v)
    ll, chi = likelihood(grid, y, v.covariance)
    individual, total = scores(early, ll)
    variable = variable_score(early, ll)
    joined = fit(study, early.density + ll, early.chi + chi)
    motion = training(study, True)
    ll_motion, chi_motion = likelihood(grid, y, v.covariance, True)
    motion_fit = fit(study, motion.density + ll_motion, motion.chi + chi_motion)
    train = study.training
    base = train.observed
    assert base is not None
    weak = noise_check(base, train.covariance)["depth_snr"] < 3
    rank = ranking(study, joined, weak=weak, variable=variable - total > math.log(10), later=(v, y))
    out.update(
        observed=y.tolist(),
        status=rank["status"],
        ranking=rank,
        centroid_only=ranking(study, motion_fit, later=(v, y), motion_only=True),
        centroid_log_score=scores(motion, ll_motion)[1],
        noise=noise_check(y, v.covariance),
        log_score=total,
        individual_scores=individual,
        variable_log_score=variable,
        variable_log_gain=variable - total,
        sensitivity=sensitivity(study, [(train, base), (v, y)]),
    )
    return out
