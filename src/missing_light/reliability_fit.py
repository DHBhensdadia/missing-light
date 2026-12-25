"""Joint geometry intervals, numerical checks and covariance sensitivity."""

from decimal import Decimal
from pathlib import Path

import numpy as np

from .activity import Vector
from .evidence import CaseError, Document, decimal_days, integer, number
from .periodic_inputs import load
from .physical_disk import limb_nodes, scaled_axis
from .physical_events import collect
from .physical_fit import Grid, search
from .reliability_noise import depth, predictive, prepare
from .reliability_priors import assumptions, budget
from .reliability_search import blocks_checked

PARAMS = ("k", "b", "hours", "axis")


def _weights(grid: Grid) -> Vector:
    scores = grid.scores
    weights = (
        np.exp(0.5 * (scores.min() - scores)) * (grid.volume * np.cos(grid.points[:, 1]))[:, None]
    )
    result: Vector = weights / weights.sum()
    return result


def sample(grid: Grid, seed: int, n: int = 4096) -> Document:
    rng = np.random.default_rng(seed)
    w = _weights(grid)
    i, j = np.unravel_index(rng.choice(w.size, n, p=w.ravel()), w.shape)
    k = np.exp(grid.points[i, 0])
    b = (1 + k) * np.sin(grid.points[i, 1])
    hours = grid.points[i, 2] * grid.width
    return dict(
        k=k, b=b, hours=hours, axis=scaled_axis(k, b, hours, grid.period_h), q=grid.nodes[j]
    )


def intervals(draws: Document) -> Document:
    """Central marginal intervals and a simultaneous rank envelope."""
    values = np.column_stack([draws[p] for p in PARAMS])
    quantiles = np.quantile(values, [0.025, 0.5, 0.975], axis=0)
    n = len(values)
    # Midranks avoid treating a tie at an edge as evidence of a unique tail.
    ranks = []
    for x in values.T:
        ordered = np.sort(x)
        ranks.append((np.searchsorted(ordered, x) + np.searchsorted(ordered, x, "right")) / (2 * n))
    distance = np.max(abs(np.column_stack(ranks) - 0.5), axis=1)
    inside = distance <= np.quantile(distance, 0.95, method="higher")
    selected = values[inside]
    return dict(
        marginal={p: quantiles[:, j].tolist() for j, p in enumerate(PARAMS)},
        joint={
            p: [float(x.min()), float(x.max())] for p, x in zip(PARAMS, selected.T, strict=True)
        },
        mass=float(inside.mean()),
        covariance=np.cov(values.T).tolist(),
        order=list(PARAMS),
    )


def diagnostics(grid: Grid, coarse: Grid, draws: Document, seed: int) -> Document:
    w = _weights(grid)
    k = np.exp(grid.points[:, 0])
    b = (1 + k) * np.sin(grid.points[:, 1])
    families: list[Document] = []
    for label, mask in [
        ("Central", b < 0.35),
        ("Off-centre", (b >= 0.35) & (b <= 1 - k)),
        ("Grazing", b > 1 - k),
    ]:
        if not mask.any():
            continue
        i, j = np.unravel_index(np.where(mask[:, None], grid.scores, np.inf).argmin(), w.shape)
        m = grid.model(int(i), int(j))
        families.append(
            dict(
                name=label,
                weight=float(w[mask].sum()),
                model=m,
                delta=float(grid.scores[i, j] - grid.scores.min()),
            )
        )
    families.sort(key=lambda f: f["delta"])
    primary = intervals(draws)
    repeat = intervals(sample(grid, seed + 1))
    earlier = intervals(sample(coarse, seed))
    checks: Document = {}
    warnings = []
    for param in PARAMS:
        a = primary["marginal"][param]
        width = a[2] - a[0]
        shift = abs(earlier["marginal"][param][1] - a[1])
        repeat_shift = abs(repeat["marginal"][param][1] - a[1])
        checks[param] = dict(grid_shift=shift, draw_shift=repeat_shift, width=width)
        if width <= 0 or shift > 0.2 * width or repeat_shift > 0.1 * width:
            warnings.append(f"Unstable interval for {param}")
    effective = 1 / float(np.sum(w.sum(axis=1) ** 2))
    best = families[0]["model"]
    if effective < 10:
        warnings.append("Concentrated geometry weights")
    if sum(f["delta"] <= 9 for f in families) > 1:
        warnings.append("Competing paths")
    if (
        not 0.71 < best["hours"] / grid.width < 1.29
        or not 0.0031 < best["k"] < 0.44
        or best["b"] / (1 + best["k"]) > 0.997
    ):
        warnings.append("Near a search limit")
    return dict(
        intervals=primary,
        families=families,
        checks=checks,
        draws=len(draws["k"]),
        effective_cells=effective,
        warnings=warnings,
    )


def audit(
    path: Path,
    clock: list[str],
    tau_min: float,
    blocks: list[int],
    seed: int,
    priors: Path | None = None,
    origin: str = "unknown",
) -> Document:
    integer(seed, "seed")
    blocks_checked(blocks)
    data = load(path)
    epoch = float(Decimal(decimal_days(clock[0], "JD TDB")) - Decimal(data.origin))
    period, width = map(float, clock[1:])
    if (
        not 0.05 <= period <= 1000
        or not 0.01 <= width <= 240
        or period <= width / 6
        or not 0.001 <= number(tau_min, "correlation minutes") <= 1440
        or origin not in ("fixed", "unknown", "searched")
    ):
        raise CaseError("Check clock and exponential correlation scale.")
    spec = assumptions(priors, data.target, data.sectors[0]["column"])
    events, coverage = collect(data, epoch, period, width)
    report: Document = dict(
        target=data.target,
        specification=data.spec,
        seed=seed,
        blocks=blocks,
        clock=dict(epoch=clock[0], period_days=period, hours=width, origin=origin),
        assumptions=spec,
        coverage=coverage,
        fits=[],
        budgets=[],
    )
    if not events:
        return dict(report, status="no complete windows")
    nodes, _ = limb_nodes(None, "")
    rows = spec["components"]
    supported = False
    for tau in (0.0, tau_min):
        visits = [prepare(v, tau) for v in events]
        draws_by_fraction = {}
        for fraction in sorted({r["fraction"] for r in rows}):
            check: list[Grid] = []
            grid = search(visits, nodes, 24 * period, width, fraction, checkpoint=check)
            best = grid.best(0)
            entry: Document = dict(tau_min=tau, fraction=fraction, gain=best["gain_chi2"])
            report["fits"].append(entry)
            if entry["gain"] < 36:
                entry.update(status="weak or incompatible signal")
                continue
            supported = True
            draws = sample(grid, seed)
            draws_by_fraction[fraction] = draws
            entry.update(status="conditional fit", **diagnostics(grid, check[0], draws, seed))
            entry["depth"] = depth(visits, best, blocks, seed)
            entry["predictive"] = predictive(visits, draws, period * 24, fraction, seed)
            if entry["predictive"]["flagged"]:
                entry["warnings"].append("Predictive discrepancy")
            # Change one measurement choice at a time on the same exposures.
            flat = [prepare(v, tau, False) for v in events]
            entry["sensitivity"] = dict(
                instant_ppm=depth(visits, best, [], seed, True)["ppm"],
                fixed_slope_ppm=depth(flat, best, [], seed)["ppm"],
            )
        report["budgets"].append(dict(tau_min=tau, budget=budget(rows, draws_by_fraction)))
    return dict(
        report, status="conditional fit audit" if supported else "weak or incompatible signal"
    )
