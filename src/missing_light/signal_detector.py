"""Independent sky votes, simultaneous telemetry and detector-period comparisons."""

from dataclasses import dataclass
from itertools import combinations

import numpy as np

from .activity import Mask, Vector, mad
from .evidence import CaseError, Document
from .reliability_search import tail
from .signal_inputs import Index, Series, Sky
from .targets import _distance


@dataclass
class Trace:
    s: Series
    bins: Index
    flags: dict[str, Mask]
    scores: dict[str, Vector]
    cell: str = ""


def _robust(x: Vector) -> Vector:
    y = x[np.isfinite(x)]
    if len(y) < 8:
        return np.full_like(x, np.nan)
    mid = float(np.median(y))
    spread = mad(y)
    if spread <= 0:
        return np.full_like(x, np.nan)
    return (x - mid) / spread


def _changes(t: Vector, y: Vector) -> Vector:
    dt = np.diff(t)
    difference = np.diff(y)
    difference[dt > 3 * np.median(dt)] = np.nan
    return np.asarray(np.r_[np.nan, np.abs(_robust(difference))], dtype=float)


def trace(s: Series, step: float) -> Trace:
    bins = np.floor(s.acquisition / step).astype(np.int64)
    clean = np.where(s.quality == 0, s.flux, np.nan)
    amplitude = -_robust(clean)
    motion = np.hypot(_changes(s.t, s.dx), _changes(s.t, s.dy))
    jump = _changes(s.t, s.flux)
    background = _robust(s.background)
    scores = dict(background=background, pointing=motion, jump=jump, dim=amplitude)
    flags = dict(
        quality=s.quality != 0,
        background=background >= 6,
        pointing=motion >= 6,
        jump=jump >= 8,
        dim=amplitude >= 5,
    )
    s.info["available"] = {k: int(np.isfinite(v).sum()) for k, v in scores.items()}
    return Trace(s, bins, flags, scores)


def _cells(group: list[Trace], sky: Sky, radius: float) -> dict[str, list[Trace]]:
    # Transitive proximity is conservative for vote suppression only. No
    # astrophysical family is formed here.
    for item in group:
        item.cell = item.s.target
    for a, b in combinations(group, 2):
        if _distance(sky[a.s.target], sky[b.s.target]) <= radius:
            left, right = sorted((a.cell, b.cell))
            for item in group:
                if item.cell == right:
                    item.cell = left
    result: dict[str, list[Trace]] = {}
    for item in group:
        result.setdefault(item.cell, []).append(item)
    return result


def _time(
    group: list[Trace], sky: Sky, radius: float, n: int, draws: int, rng: np.random.Generator
) -> Document:
    cells = _cells(group, sky, radius)
    risk = np.zeros(n, int)
    votes = np.zeros(n, int)
    kinds = {k: np.zeros(n, int) for k in group[0].flags}
    shifted = np.zeros((draws, n), dtype=np.int16)
    for members in cells.values():
        active = np.zeros(n, bool)
        hits = {k: np.zeros(n, bool) for k in kinds}
        for tr in members:
            use = (tr.bins >= 0) & (tr.bins < n)
            active[tr.bins[use]] = True
            tr.s.info["cell"] = tr.cell
            tr.s.info["bins"] = np.unique(tr.bins[use]).tolist()
            tr.s.info["triggers"] = {
                kind: np.unique(tr.bins[use & mask]).tolist() for kind, mask in tr.flags.items()
            }
            for key, arr in tr.flags.items():
                hits[key][tr.bins[use & arr]] = True
        for name, hit in hits.items():
            kinds[name] += hit
        union = np.logical_or.reduce(list(hits.values()))
        risk += active
        votes += union
        # Rotate each group's complete pattern over its own observed bins.
        # Gaps and the number at risk in each original bin stay fixed.
        indices = np.flatnonzero(active)
        if len(indices):
            shifts = rng.integers(len(indices), size=(draws, 1))
            shifted[:, indices] += union[indices][(np.arange(len(indices)) + shifts) % len(indices)]
    peak = int(votes.max())
    maxima = shifted.max(axis=1).tolist()
    return dict(
        cells={k: [r.s.target for r in v] for k, v in cells.items()},
        observed=risk.tolist(),
        votes=votes.tolist(),
        causes={k: x.tolist() for k, x in kinds.items()},
        peak=int(np.argmax(votes)) if peak else None,
        maximum=peak,
        null_maxima=maxima,
        tail=tail(maxima, peak) if len(cells) >= 2 else None,
    )


def _periods(
    maps: list[Document], signals: list[Document], trials: int, rng: np.random.Generator
) -> None:
    # A cell contributes at most once at each trial period, including in
    # permutations. A multiple system always moves as one unit.
    declared = {r["target"] for r in signals}
    for track in maps:
        track["clock_cells"] = [
            names for names in track["cells"].values() if declared.intersection(names)
        ]
    maps = [d for d in maps if d["clock_cells"]]
    groups = [d["clock_cells"] for d in maps]
    memberships = [set(names) for cells in groups for names in cells]
    grid = sorted({r["period_days"] for r in signals if any(r["target"] in g for g in memberships)})
    if not grid:
        return
    periods = np.array(grid)
    votes = np.zeros((len(memberships), len(grid)), int)
    for i, targets in enumerate(memberships):
        for r in signals:
            if r["target"] in targets:
                votes[i, np.abs(np.log(periods / r["period_days"])) <= np.log(1.005)] = 1
    sizes = np.array([len(g) for g in groups])
    starts = np.cumsum(sizes) - sizes

    def counts(values: Index) -> Index:
        return np.add.reduceat(values, starts, axis=0)

    observed = counts(votes)
    total = votes.sum(axis=0)
    maxima = []
    if len(groups) > 1:

        def excess(per_detector: Index) -> Vector:
            return np.asarray(
                per_detector / sizes[:, None]
                - (total - per_detector) / (len(votes) - sizes[:, None]),
                dtype=float,
            )

        contrasts = excess(observed)
        for _ in range(trials):
            maxima.append(float(excess(counts(rng.permutation(votes))).max()))
    for i, d in enumerate(maps):
        d["periods"] = [
            dict(
                days=p,
                count=int(observed[i, j]),
                others=int(total[j] - observed[i, j]),
                other_cells=int(len(votes) - sizes[i]),
                excess=float(contrasts[i, j]) if maxima else None,
            )
            for j, p in enumerate(grid)
        ]
        peak = int(np.argmax(contrasts[i] if maxima else observed[i]))
        d.update(
            period_peak=peak,
            period_tail=tail(maxima, float(contrasts[i, peak])) if maxima else None,
            period_maxima=maxima,
        )


def survey(
    traces: list[Trace],
    signals: list[Document],
    sky: Sky,
    settings: Document,
    trials: int,
    seed: int,
) -> list[Document]:
    n = int(np.ceil(settings["span"] * 1440 / settings["bin_minutes"]))
    if n * len(traces) * trials > 100_000_000:
        raise CaseError("Choose wider time bins, fewer targets or fewer trials.")
    rng = np.random.default_rng(seed)
    maps = []
    for key in sorted({r.s.key for r in traces}):
        group = [r for r in traces if r.s.key == key]
        result = _time(group, sky, settings["radius_arcsec"], n, trials, rng)
        result.update(
            detector=key,
            sector=group[0].s.info["sector"],
            corrected=group[0].s.info["corrected"],
            periods=[],
            period_peak=None,
            period_tail=None,
            period_maxima=[],
        )
        maps.append(result)
    for sector in sorted({r["sector"] for r in maps}):
        _periods([r for r in maps if r["sector"] == sector], signals, trials, rng)
    return maps
