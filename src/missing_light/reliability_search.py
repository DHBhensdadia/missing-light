"""Calibrate a declared family of periodic searches on common noise trials."""

import math
from dataclasses import replace
from pathlib import Path

import numpy as np

from .activity import Vector
from .evidence import CaseError, Document, integer
from .periodic_inputs import Data, load
from .periodic_search import search
from .sparse_events import segments

BRANCHES = ("raw", "linear", "cap-bright")


def blocks_checked(blocks: list[int]) -> None:
    if not 2 <= len(blocks) <= 5 or len(set(blocks)) != len(blocks):
        raise CaseError("Choose two to five distinct block lengths in samples.")
    for size in blocks:
        integer(size, "block length", 2, 2048)


def resample(rng: np.random.Generator, values: Vector, size: int, count: int) -> Vector:
    """Draw ordinary overlapping moving blocks within a single unbroken run."""
    n = len(values)
    if n < 2 * size:
        raise CaseError("Need at least two blocks in each run.")
    starts = rng.integers(n - size + 1, size=(count, math.ceil(n / size)))
    indices = (starts[:, :, None] + np.arange(size)).reshape(count, -1)[:, :n]
    result: Vector = values[indices]
    return result


def tail(samples: list[float], observed: float) -> Document:
    n = len(samples)
    hits = sum(v >= observed for v in samples)
    # Wilson interval for the raw binomial count, separate from the rank estimate.
    z = 1.95996398454
    p = hits / n
    center = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return dict(
        trials=n,
        exceedances=hits,
        rank=(1 + hits) / (1 + n),
        resolution=1 / (n + 1),
        wilson95=[max(0.0, center - half), min(1.0, center + half)],
    )


def _preprocess(data: Data, runs: list[tuple[int, int]], branch: str) -> Data:
    if branch == "raw":
        return data
    y = data.flux.copy()
    for i, j in runs:
        t = data.time[i:j]
        root = np.sqrt(data.weight[i:j])
        if branch == "linear":
            x = np.column_stack((np.ones(len(t)), t - np.mean(t)))
            y[i:j] -= x @ np.linalg.lstsq(x * root[:, None], y[i:j] * root, rcond=None)[0]
        elif branch == "cap-bright":
            y[i:j] = np.minimum(y[i:j], np.median(y[i:j]) + 4 / root)
    return replace(data, flux=y)


def replay(data: Data, runs: list[tuple[int, int]], branches: list[str]) -> Document:
    scans = []
    for branch in branches:
        result = search(_preprocess(data, runs, branch))
        peak = result["alternatives"][0] if result["alternatives"] else None
        scans.append(
            dict(
                branch=branch,
                peak=peak,
                status=result["status"],
                phases=result["phase_trials"],
                crossed=result["threshold_crossed"],
            )
        )
    valid = [s for s in scans if s["peak"] is not None]
    winner = max(valid, key=lambda s: s["peak"]["score"], default=None)
    return dict(
        winner=winner["branch"] if winner else None,
        maximum=winner["peak"]["score"] if winner else None,
        branches=scans,
    )


def calibrate(
    path: Path, branches: list[str], trials: int, blocks: list[int], seed: int
) -> Document:
    integer(trials, "null trials", 1, 10000)
    integer(seed, "seed")
    blocks_checked(blocks)
    if not branches or not set(branches) <= set(BRANCHES) or len(set(branches)) != len(branches):
        raise CaseError("Supply distinct supported search branches.")
    data = load(path)
    runs = segments(data)
    grid = data.limits.grid(data.span, len(data.time))
    profiles = sum(len(g["hours"]) for g in grid)
    repeats = len(branches) * (1 + trials * (1 + len(blocks)))
    if profiles * repeats > 2000000 or profiles * repeats * len(data.rows) > 3e9:
        raise CaseError("Narrow the trial plan before looking at the data. Search budget exceeded.")
    observed = replay(data, runs, branches)
    report: Document = dict(
        target=data.target,
        specification=data.spec,
        origin=data.origin,
        threshold=data.limits.threshold,
        periods=len(grid),
        seed=seed,
        requested_trials=trials,
        runs=[j - i for i, j in runs],
        observed=observed,
        nulls=[],
        blocks=blocks,
        branches=branches,
    )
    if observed["maximum"] is None:
        return dict(report, status="insufficient search coverage")
    root = np.sqrt(data.weight)
    residuals = [
        (data.flux[i:j] - np.average(data.flux[i:j], weights=data.weight[i:j])) * root[i:j]
        for i, j in runs
    ]
    for size in [0, *blocks]:
        label = "Independent Gaussian" if not size else f"Blocks of {size}"
        group: Document = dict(label=label, block=size, results=[])
        report["nulls"].append(group)
        if size and any(len(z) < size * 2 or np.ptp(z) == 0 for z in residuals):
            group.update(status="insufficient residual support", tail=None)
            continue
        for trial in range(trials):
            rng = np.random.default_rng([seed, size, trial])
            noise = (
                np.concatenate([resample(rng, z, size, 1)[0] for z in residuals])
                if size
                else rng.standard_normal(len(root))
            )
            item = replay(replace(data, flux=noise / root), runs, branches)
            if item["maximum"] is None:
                raise CaseError("A null lost phase coverage. No conditional denominator reported.")
            group["results"].append(dict(trial=trial, **item))
        sample = [r["maximum"] for r in group["results"]]
        group.update(
            status="evaluated",
            tail=tail(sample, observed["maximum"]),
            crossings=sum(x >= data.limits.threshold for x in sample),
            branch_tails=[
                dict(
                    branch=branch,
                    **tail(
                        [r["branches"][idx]["peak"]["score"] for r in group["results"]],
                        observed["branches"][idx]["peak"]["score"],
                    ),
                )
                for idx, branch in enumerate(branches)
            ],
        )
    return dict(report, status="conditional search replay")
