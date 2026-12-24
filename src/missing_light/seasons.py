"""Compare supplied clocks on fixed samples with separate seasonal nuisance fits."""

import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Context, Decimal, localcontext
from itertools import pairwise
from pathlib import Path
from statistics import mean

from .evidence import (
    CaseError,
    Document,
    Observation,
    decimal_days,
    integer,
    read_input,
)


@dataclass
class Season:
    offsets: list[Decimal] = field(default_factory=list)
    flux: list[float] = field(default_factory=list)
    excluded: int = 0
    repeats: int = 0
    sources: list[str] = field(default_factory=list)


def join_seasons(
    observations: Iterable[Observation], origin: Decimal, mask: set[tuple[str, int]]
) -> tuple[dict[str, Season], Document]:
    """Reconcile exposures before excluding any explicitly masked samples."""
    remaining = mask.copy()
    seasons: dict[str, Season] = {}
    by_time: dict[Decimal, tuple[str, int]] = {}
    reductions: dict[str, tuple[str, str]] = {}
    by_key: dict[tuple[str, int], tuple[Decimal | None, float | None, int]] = {}
    identity: Document = {}
    for obs in observations:
        key = {k: obs.metadata[k] for k in ("target", "flux_column", "flux_unit", "time_scale")}
        if identity and identity != key:
            raise CaseError("Use one target, time scale, flux column and unit.")
        identity = key
        name = obs.metadata["observation"]
        reduction = (obs.metadata["product"], obs.metadata["release"])
        if reductions.setdefault(name, reduction) != reduction:
            raise CaseError("Use a single product and release within each season.")
        season = seasons.setdefault(name, Season())
        season.sources.append(obs.fingerprint)
        shift = Decimal(obs.metadata["reference_jd"]) - origin
        for sample in obs.samples.values():
            if len(by_key) >= 200000:
                raise CaseError("Season comparison limited to 200,000 rows.")
            when = None if sample.time is None else Decimal(sample.time) + shift
            exposure = (name, sample.cadence)
            record = (when, sample.flux, sample.quality)
            if exposure in by_key:
                if by_key[exposure] != record:
                    raise CaseError("Conflicting exposure. Select a single reduction per season.")
                season.repeats += 1
                continue
            by_key[exposure] = record
            if when is not None:
                if when in by_time:
                    raise CaseError("Same midpoint under different exposure keys.")
                by_time[when] = exposure
            remaining.discard(exposure)
            if exposure in mask or when is None or sample.quality or sample.flux is None:
                season.excluded += 1
            else:
                season.offsets.append(when)
                season.flux.append(sample.flux)
    if remaining:
        raise CaseError("Mask references an unknown observation or cadence.")
    if len(seasons) < 2:
        raise CaseError("Need at least two distinct observing seasons.")
    spans = sorted((min(s.offsets), max(s.offsets)) for s in seasons.values() if s.offsets)
    if any(a[1] >= b[0] for a, b in pairwise(spans)):
        raise CaseError("Overlapping season spans require a reconciled product.")
    return seasons, identity


def _rms(values: list[float], center: float) -> float:
    return math.sqrt(mean((v - center) ** 2 for v in values))


def _fit(values: list[float], inside: list[bool], minimum: int) -> Document:
    core = [v for v, flag in zip(values, inside, strict=True) if flag]
    outside = [v for v, flag in zip(values, inside, strict=True) if not flag]
    counts = dict(inside=len(core), outside=len(outside))
    if min(len(core), len(outside)) < minimum:
        return dict(counts, status="insufficient_support")
    baseline = mean(outside)
    if baseline <= 0:
        return dict(counts, status="nonpositive_baseline")
    # Use the same null scatter and floor across clocks, independent of the in-box set.
    scale = mean(values)
    if scale <= 0:
        return dict(counts, status="nonpositive_mean")
    level = mean(core)
    flat = _rms(values, scale)
    residuals = [v - (level if flag else baseline) for v, flag in zip(values, inside, strict=True)]
    rms = _rms(residuals, 0)
    depth = 1e6 * (1 - level / baseline)
    if not math.isfinite(depth):
        raise CaseError("Rescale the seasonal flux.")
    floor = scale * 1e-6
    if floor <= 0:
        raise CaseError("Rescale the seasonal baseline.")

    def cost(scatter: float) -> float:
        sigma = max(floor, scatter)
        return len(values) * (2 * math.log(sigma) + (scatter / sigma) ** 2)

    return dict(
        counts,
        status="fit",
        baseline=baseline,
        core=level,
        loss_ppm=depth,
        noise_rms=rms,
        noise_floor=floor,
        flat_rms=flat,
        improvement=cost(flat) - cost(rms),
    )


def _trial(
    seasons: dict[str, Season], epoch: str, period: str, duration: Decimal, minimum: int
) -> Document:
    outputs: Document = {}
    for name, season in seasons.items():
        inside = []
        cycles: set[int] = set()
        p = Decimal(period)
        for t in season.offsets:
            # Decimal remainder-near wraps both sides of the epoch without losing JD precision.
            delta = t - Decimal(epoch)
            distance = delta.remainder_near(p)
            include = abs(distance) * 48 <= duration
            inside.append(include)
            if include:
                cycles.add(int((delta - distance) / p))
        result = _fit(season.flux, inside, minimum)
        result["cycles"] = sorted(cycles)
        outputs[name] = result
    valid = all(s["status"] == "fit" for s in outputs.values())
    score = sum(s["improvement"] for s in outputs.values()) if valid else None
    return dict(epoch=epoch, period_days=period, seasons=outputs, score=score)


def compare_seasons(
    paths: list[Path],
    reference: str,
    epochs: list[str],
    periods: list[str],
    duration_hours: str,
    minimum: int = 3,
) -> Document:
    if not 2 <= len(paths) <= 32:
        raise CaseError("Supply 2 to 32 prepared tables.")
    validate_grid(reference, epochs, periods, duration_hours, minimum)
    with localcontext(Context(prec=60)):
        seasons, identity = join_seasons(
            (Observation.parse(read_input(p)) for p in paths), Decimal(reference), set()
        )
    return fit_grid(seasons, identity, reference, epochs, periods, duration_hours, minimum)


def validate_grid(
    reference: str, epochs: list[str], periods: list[str], duration_hours: str, minimum: int
) -> None:
    integer(minimum, "minimum", 2, 40000)
    decimal_days(reference, "reference JD")
    duration = Decimal(decimal_days(duration_hours, "duration in hours"))
    if not epochs or not periods or len(epochs) * len(periods) > 256 or duration <= 0:
        raise CaseError("Supply a positive duration and between 1 and 256 clocks.")
    with localcontext(Context(prec=60)):
        for epoch in epochs:
            decimal_days(epoch, "epoch")
        for period in periods:
            if Decimal(decimal_days(period, "period")) * 24 <= duration:
                raise CaseError("Period must exceed duration.")


def fit_grid(
    seasons: dict[str, Season],
    identity: Document,
    reference: str,
    epochs: list[str],
    periods: list[str],
    duration_hours: str,
    minimum: int,
) -> Document:
    """Evaluate validated clocks on a reconciled set of exposures."""
    duration = Decimal(duration_hours)
    with localcontext(Context(prec=60)):
        if sum(len(s.flux) for s in seasons.values()) * len(epochs) * len(periods) > 5000000:
            raise CaseError("Narrow the trial grid to five million sample evaluations.")
        try:
            trials = [_trial(seasons, e, p, duration, minimum) for e in epochs for p in periods]
        except OverflowError as error:
            raise CaseError("Rescale the seasonal flux.") from error
    status, winners = rank(trials)
    return dict(
        identity=identity,
        reference_jd=reference,
        duration_hours=duration_hours,
        minimum=minimum,
        inputs=input_summary(seasons),
        trials=trials,
        best_indices=winners,
        status=status,
    )


def input_summary(seasons: dict[str, Season]) -> Document:
    return {
        name: dict(used=len(s.flux), excluded=s.excluded, duplicates=s.repeats, inputs=s.sources)
        for name, s in seasons.items()
    }


def rank(trials: list[Document]) -> tuple[str, list[int]]:
    eligible = [t for t in trials if t["score"] is not None]
    best = max((t["score"] for t in eligible), default=None)
    winners = [
        i
        for i, t in enumerate(trials)
        if best is not None
        and t["score"] is not None
        and math.isclose(t["score"], best, rel_tol=1e-12, abs_tol=1e-9)
    ]
    status = "unsupported" if not winners else "ambiguous" if len(winners) > 1 else "ranked"
    if best is not None and best <= 1e-9:
        status = "no_improvement"
        winners = []
    return status, winners
