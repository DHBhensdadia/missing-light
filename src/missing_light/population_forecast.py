"""Paired calendar experiments on a fixed cohort of circular orbits."""

import math

import numpy as np
from numpy.typing import NDArray

from .activity import Mask, Vector
from .evidence import CaseError, Document
from .physical_orbit import R_EARTH, R_SUN, semimajor
from .population_gap import interval
from .trial_models import overlap

type Indices = NDArray[np.int64]
type Events = tuple[Indices, Vector]
# Dates through day 100000 at P >= 0.3 days, including a partial leading epoch.
STRIDE = 1_000_000


def coverage(block: Document, left: Vector, right: Vector, rng: np.random.Generator) -> Vector:
    """Squared exposure fractions for disjoint cadence slots, independently thinned."""
    step = block["cadence_min"] / 1440
    length = block["exposure_min"] / 1440
    slots = math.floor(((block["end"] - block["start"]) * 1440 + 1e-8) / block["cadence_min"])
    origin = block["start"] + (step - length) / 2
    a = np.maximum(0, np.floor((left - origin - length) / step).astype(np.int64) + 1)
    b = np.minimum(slots - 1, np.ceil((right - origin) / step).astype(np.int64) - 1)
    duty = block["duty"]
    full: Vector = rng.binomial(np.maximum(0, b - a - 1), duty).astype(float)
    for idx, valid in ((a, b >= a), (b, b > a)):
        start = origin + idx * step
        fraction = (np.minimum(right, start + length) - np.maximum(left, start)) / length
        keep = valid & (rng.random(len(left)) < duty)
        full[keep] += np.clip(fraction[keep], 0, 1) ** 2
    return full


def _events(
    blocks: list[Document], epoch: Vector, half: Vector, period: float, rng: np.random.Generator
) -> Events:
    ids = []
    weights = []
    for block in blocks:
        if block["duty"] == 0:
            continue
        first = np.ceil((block["start"] - half - epoch) / period).astype(np.int64)
        last = np.floor((block["end"] + half - epoch) / period).astype(np.int64)
        lengths = last - first + 1
        owner = np.repeat(np.arange(len(epoch)), lengths)
        k = np.arange(len(owner)) + (first - lengths.cumsum() + lengths)[owner]
        center = epoch[owner] + period * k
        exposure = coverage(block, center - half[owner], center + half[owner], rng)
        use = exposure > 1e-12
        ids.append(owner[use] * STRIDE + k[use] + 2)
        weights.append(exposure[use] / block["white_ppm"] ** 2)
    if not ids:
        return np.empty(0, dtype=np.int64), np.empty(0)
    return np.concatenate(ids), np.concatenate(weights)


def detect(f: Document, depth: Vector, activity: float, *segments: Events) -> Mask:
    """Combine information first, giving each distinct transit a single red noise floor."""
    keys, j = np.unique(np.concatenate([s[0] for s in segments]), return_inverse=True)
    weight = np.bincount(j, weights=np.concatenate([s[1] for s in segments]))
    index = keys // STRIDE
    count = np.bincount(index, minlength=len(depth))
    info = np.bincount(index, weights=weight / (1 + weight * activity**2), minlength=len(depth))
    return np.asarray((count >= f["min_events"]) & (depth**2 * info >= f["snr"] ** 2), dtype=bool)


def _cohort(
    f: Document, c: Document, g: Document, draws: int, seed: np.random.SeedSequence
) -> Vector:
    orbit, current, extra = seed.spawn(3)
    rng = np.random.default_rng(orbit)
    baseline = np.random.default_rng(current)
    # Give identical alternatives identical weather, even when the menu is reordered.
    weather = [np.random.default_rng(extra) for _ in f["extensions"]]
    period = c["period_days"]
    planet = c["radius_earth"] * R_EARTH
    tally = np.zeros((len(weather) + 2, draws))
    size = draws * c["count"]
    # The work cap bounds a batch at about 750k epoch slots. Adding another
    # alternative must never change how the baseline consumes its random stream.
    chunk = max(1, size // 200)
    for start in range(0, size, chunk):
        n = min(size - start, chunk)
        star = R_SUN * rng.lognormal(np.log(g["radius_sun"]), g["radius_log_sd"], n)
        axis = semimajor(period, rng.lognormal(np.log(g["mass_sun"]), g["mass_log_sd"], n))
        if np.any(star + planet >= axis) or np.any(planet >= star):
            raise CaseError("Require detached forecast planets smaller than their stars.")
        cosine = rng.random(n)
        transiting = cosine * axis < star + planet
        if not transiting.any():
            continue
        draw = (start + np.flatnonzero(transiting)) // c["count"]
        tally[0] += np.bincount(draw, minlength=draws)
        ratio = planet / star[transiting]
        separation = axis[transiting] / star[transiting]
        impact = cosine[transiting] * separation
        chord = np.sqrt(np.maximum(0, (1 + ratio) ** 2 - impact**2))
        half = period / (2 * np.pi) * np.arcsin(chord / np.sqrt(separation**2 - impact**2))
        depth = np.array([overlap(z, k) for z, k in zip(impact, ratio, strict=True)]) * 1e6
        epoch = rng.uniform(0, period, len(draw))
        before = _events(f["current"], epoch, half, period, baseline)
        found = detect(f, depth, c["activity_ppm"], before)
        tally[1] += np.bincount(draw[found], minlength=draws)
        for i, e in enumerate(f["extensions"]):
            after = _events(e["blocks"], epoch, half, period, weather[i])
            extended = detect(f, depth, c["activity_ppm"], before, after)
            tally[i + 2] += np.bincount(draw[extended & ~found], minlength=draws)
    return tally


def _result(tally: Vector) -> Document:
    return dict(
        transiting=interval(tally[0]),
        current=interval(tally[1]),
        extensions=[
            dict(
                gain=interval(gain),
                total=interval(tally[1] + gain),
                mean_gain=float(gain.mean()),
                any_gain=float(np.mean(gain > 0)),
            )
            for gain in tally[2:]
        ],
    )


def forecast(plan: Document, seed: np.random.SeedSequence) -> Document | None:
    f = plan["forecast"]
    if f is None:
        return None
    groups = {g["name"]: g for g in plan["groups"]}
    tally = np.zeros((len(f["extensions"]) + 2, plan["draws"]))
    rows = []
    for c, stream in zip(f["cohort"], seed.spawn(len(f["cohort"])), strict=True):
        member = _cohort(f, c, groups[c["group"]], plan["draws"], stream)
        rows.append(_result(member))
        tally += member
    return dict(**_result(tally), cohort=rows, paired_counts=tally.T.astype(int).tolist())
