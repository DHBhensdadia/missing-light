"""Time-domain interventions for paired development experiments."""

import itertools
import math
from dataclasses import dataclass
from random import Random
from statistics import correlation, fmean, median, pstdev

from .evidence import CaseError, Document

NULLS = ("original", "inverted", "blocks", "correlated")
IMPOSTORS = ("binary", "grazing", "spot", "artifact")
ARMS = (*NULLS, "injected", "twin", *IMPOSTORS)


def overlap(z: float, k: float) -> float:
    """Intersection of a unit disk with a disk of radius k, in stellar disk units."""
    if z >= 1 + k:
        return 0.0
    if z <= 1 - k:
        return k * k
    x = (1 + z * z - k * k) / (2 * z)
    y = (z - x) / k
    area = (
        math.acos(min(1.0, max(-1.0, x)))
        + k * k * math.acos(min(1.0, max(-1.0, y)))
        - z * math.sqrt(max(0.0, 1 - x * x))
    ) / math.pi
    return min(k * k, max(0.0, area))


@dataclass(frozen=True)
class Orbit:
    period: float
    epoch: float
    radius: float
    impact: float
    density: float
    fraction: float

    @property
    def scaled_axis(self) -> float:
        # Circular orbit, negligible companion mass, density in g cm^-3.
        return math.cbrt(
            6.67430e-11 * 1000 * self.density * (86400 * self.period) ** 2 / (3 * math.pi)
        )

    @property
    def duration(self) -> float:
        if self.scaled_axis <= 1 + self.radius or self.impact >= 1 + self.radius:
            raise CaseError("Require a detached, transiting orbit.")
        ratio = ((1 + self.radius) ** 2 - self.impact**2) / (self.scaled_axis**2 - self.impact**2)
        return self.period / math.pi * math.asin(math.sqrt(ratio))


def templates(
    times: list[float], orbit: Orbit, exposure: float, steps: int = 31
) -> tuple[Document, Document]:
    """Integrate over each exposure before matching the sampled maximum loss."""
    half = orbit.duration / 2
    if exposure > 2 * half:
        raise CaseError("The exposure exceeds the transit duration.")
    axis = orbit.scaled_axis
    b = orbit.impact
    amp = math.sqrt(axis**2 - b * b)
    shapes: dict[str, list[float]] = {name: [] for name in ("injected", *IMPOSTORS)}
    supported: dict[int, int] = {}
    for t in times:
        d = math.remainder(t - orbit.epoch, orbit.period)
        signal = binary = grazing = spot = artifact = 0.0
        if abs(d) <= half + exposure / 2:
            for j in range(steps):
                phase = d + exposure * ((j + 0.5) / steps - 0.5)
                u = abs(phase) / half
                if u > 1:
                    continue
                z = math.hypot(b, amp * math.sin(2 * math.pi * phase / orbit.period))
                signal += overlap(z, orbit.radius) * orbit.fraction
                # Straight chords with the same contact time for morphology controls.
                binary += overlap(1.5 * u, 0.5)
                grazing += overlap(math.sqrt(1.05**2 + (1.25**2 - 1.05**2) * u * u), 0.25)
                spot += 0.5 * (1 + math.cos(math.pi * u))
                artifact += float(u <= 0.8)
        if signal > 0:
            cycle = round((t - orbit.epoch) / orbit.period)
            supported[cycle] = supported.get(cycle, 0) + 1
        for name, value in zip(shapes, (signal, binary, grazing, spot, artifact), strict=True):
            shapes[name].append(value / steps)
    peak = max(shapes["injected"])
    available = peak > 0 and all(max(values) > 0 for values in shapes.values())
    scales: dict[str, float] = {}
    if available:
        for name in IMPOSTORS:
            scale = peak / max(shapes[name])
            scales[name] = scale
            shapes[name] = [v * scale for v in shapes[name]]
    else:
        for name in IMPOSTORS:
            shapes[name] = [0.0] * len(times)
    shapes["twin"] = shapes["injected"]
    cycles = sorted(k for k, count in supported.items() if count >= 2)
    return shapes, dict(
        duration=2 * half,
        depth_ppm=peak * 1e6,
        matched=available,
        scales=scales,
        cycles=cycles,
        eligible=len(cycles) >= 2,
        sampled={name: max(values) * 1e6 for name, values in shapes.items()},
    )


def scatter(flux: list[float]) -> float:
    center = median(flux)
    mad = median(abs(y - center) for y in flux)
    return max(1e-12, 1.4826 * mad if mad else pstdev(flux))


def _segments(times: list[float]) -> list[tuple[int, int]]:
    gaps = [b - a for a, b in itertools.pairwise(times)]
    typical = median(gaps)
    cuts = [0, *[i + 1 for i, dt in enumerate(gaps) if dt > 1.5 * typical], len(times)]
    return list(itertools.pairwise(cuts))


def describe(values: list[float], segments: list[tuple[int, int]], limit: float) -> Document:
    """Use the original scale for both tails and never join runs across a gap."""
    info: Document = {}
    for lag in (1, 5):
        pairs = [(values[i - lag], values[i]) for a, b in segments for i in range(a + lag, b)]
        rho = None
        if len(pairs) >= 3:
            left, right = zip(*pairs, strict=True)
            if max(left) > min(left) and max(right) > min(right):
                rho = correlation(left, right)
        info[f"lag{lag}"] = dict(pairs=len(pairs), correlation=rho)
    for name, sign in (("bright", 1), ("dim", -1)):
        counts = runs = longest = 0
        for a, b in segments:
            length = 0
            for i in range(a, b):
                if sign * (values[i] - 1) > limit:
                    counts += 1
                    runs += int(length == 0)
                    length += 1
                    longest = max(longest, length)
                else:
                    length = 0
        info[name] = dict(points=counts, runs=runs, longest=longest)
    return info


def nulls(
    times: list[float], flux: list[float], block: int, rng: Random
) -> tuple[dict[str, list[float]], Document]:
    spans = _segments(times)
    limit = 5 * scatter(flux)
    before = describe(flux, spans, limit)
    rho = max(-0.98, min(0.98, before["lag1"]["correlation"] or 0.0))
    sd = pstdev(flux)
    shuffled = []
    simulated = []
    movable = 0
    for start, end in spans:
        stop = end - (end - start) % block
        chunks = [flux[i : i + block] for i in range(start, stop, block)]
        if len(chunks) > 1:
            movable += len(chunks)
            order = list(range(len(chunks)))
            rng.shuffle(order)
            if order == sorted(order):
                order = order[1:] + order[:1]
            for index in order:
                shuffled.extend(chunks[index])
        else:
            for chunk in chunks:
                shuffled.extend(chunk)
        shuffled.extend(flux[stop:end])
        x = rng.gauss(0, sd)
        for _ in range(start, end):
            simulated.append(1 + x)
            x = rho * x + rng.gauss(0, sd * math.sqrt(1 - rho**2))
    controls = dict(
        original=flux, inverted=[2 - y for y in flux], blocks=shuffled, correlated=simulated
    )
    diagnostics = {k: describe(y, spans, limit) for k, y in controls.items()}
    return controls, dict(
        segments=len(spans),
        movable_blocks=movable,
        changed=sum(a != b for a, b in zip(flux, shuffled, strict=True)),
        rho=rho,
        threshold=limit,
        diagnostics=diagnostics,
    )


def control_test(times: list[float], flux: list[float], orbit: Orbit, threshold: float) -> Document:
    """Conservative contamination screen even when a stronger unrelated peak wins."""
    core = []
    outside = []
    events: dict[int, list[float]] = {}
    half = orbit.duration / 2
    for t, y in zip(times, flux, strict=True):
        if abs(math.remainder(t - orbit.epoch, orbit.period)) <= half:
            core.append(y)
            events.setdefault(round((t - orbit.epoch) / orbit.period), []).append(y)
        else:
            outside.append(y)
    score = None
    if len(core) >= 4 and len(outside) >= 4 and len(events) >= 2:
        score = (fmean(outside) - fmean(core)) / (
            scatter(flux) * math.sqrt(1 / len(core) + 1 / len(outside))
        )
    return dict(score=score, veto=score is not None and score >= threshold)
