"""A supplied TDB window and a descriptive, reproducible loss measurement."""

import math
import platform
import sqlite3
from dataclasses import asdict, dataclass
from decimal import Context, Decimal, localcontext
from importlib.metadata import version
from pathlib import Path
from statistics import median, stdev

from .evidence import (
    MAX_ROWS,
    CaseError,
    Document,
    Observation,
    decimal_days,
    digest,
    integer,
    number,
)

METHOD = "window-loss/v1"
BANDS = ("pre", "center", "post")
BOUNDS = {
    "minimum": (1, MAX_ROWS),
    "draws": (2, 512),
    "seed": (0, 2**63 - 1),
    "atol_ppm": (0, 1_000_000),
    "rtol": (0, 1),
}


@dataclass(frozen=True)
class Window:
    center: str
    duration_hours: str
    seed: int
    minimum: int = 10
    draws: int = 128
    atol_ppm: float = 1e-6
    rtol: float = 1e-12

    def __post_init__(self) -> None:
        decimal_days(self.center, "window centre")
        if Decimal(decimal_days(self.duration_hours, "duration in hours")) <= 0:
            raise CaseError("Duration must be positive.")
        for name in ("minimum", "draws", "seed"):
            integer(getattr(self, name), name, *BOUNDS[name])
        for name in ("atol_ppm", "rtol"):
            low, high = BOUNDS[name]
            if not low <= number(getattr(self, name), name) <= high:
                raise CaseError(f"{name} must be between {low} and {high}.")

    def manifest(self) -> Document:
        return {
            "method": METHOD,
            "model": None,
            "generator": "PCG64",
            "parameters": asdict(self),
            "bounds": {
                **{k: list(v) for k, v in BOUNDS.items()},
                "center": "TDB day offset",
                "duration_hours": "positive",
                "decimal_format": "up to 9 integer and 18 fractional digits",
            },
            "intervals_in_durations": {"pre": [-2, -1], "center": [-0.30, 0.30], "post": [1, 2]},
            "selection": "inclusive edges, quality zero, finite time and flux, manual mask",
        }


def environment() -> Document:
    # Normalize checkout line endings. Include the parser as well as the calculation.
    from . import evidence

    return {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "os": platform.system(),
        "release": platform.release(),
        "machine": platform.machine(),
        "package": version("missing-light"),
        "numpy": version("numpy"),
        "sqlite": sqlite3.sqlite_version,
        "method_sha256": digest(Path(__file__).read_text(encoding="utf8").encode()),
        "parser_sha256": digest(Path(evidence.__file__).read_text(encoding="utf8").encode()),
    }


def _select(obs: Observation, mask: Document, window: Window) -> tuple[Document, list[list[float]]]:
    members: dict[str, list[int]] = {band: [] for band in BANDS}
    values: dict[str, list[float]] = {band: [] for band in BANDS}
    rejected = {"quality": 0, "missing_time": 0, "missing_flux": 0, "manual": 0}
    with localcontext(Context(prec=40)):
        center = Decimal(window.center)
        duration = Decimal(window.duration_hours)
        inner = duration * Decimal("0.3")
        outer = duration * 2
        for s in obs.samples.values():
            masked = str(s.cadence) in mask
            rejected["quality"] += int(s.quality != 0)
            rejected["missing_time"] += int(s.time is None)
            rejected["missing_flux"] += int(s.flux is None)
            rejected["manual"] += int(masked)
            if s.time is None or s.flux is None or s.quality or masked:
                continue
            hours = (Decimal(s.time) - center) * 24
            if -outer <= hours <= -duration:
                band = "pre"
            elif -inner <= hours <= inner:
                band = "center"
            elif duration <= hours <= outer:
                band = "post"
            else:
                continue
            members[band].append(s.cadence)
            values[band].append(s.flux)
    support = {
        "members": members,
        "counts": {b: len(members[b]) for b in BANDS},
        "product_exclusions": rejected,
    }
    return support, [values[b] for b in BANDS]


def _loss(bands: list[list[float]]) -> float | None:
    left, center, right = (median(values) for values in bands)
    baseline = (left + right) / 2
    if not math.isfinite(baseline) or not math.isfinite(center):
        raise CaseError("Median overflow. Rescale the flux before measuring.")
    if baseline <= 0:
        return None
    loss = 1_000_000 * (1 - center / baseline)
    if not math.isfinite(loss):
        raise CaseError("Loss overflow. Check the input flux and baseline.")
    return loss


def compute(obs: Observation, mask: Document, window: Window) -> Document:
    """Resample within each band, retaining only one draw at a time."""
    import numpy as np

    result, bands = _select(obs, mask, window)
    if min(map(len, bands)) < window.minimum:
        return {**result, "status": "insufficient_samples"}
    loss = _loss(bands)
    if loss is None:
        return {**result, "status": "nonpositive_baseline"}
    result.update(status="measured", loss_ppm=loss)
    rng = np.random.Generator(np.random.PCG64(window.seed))
    draws = []
    for _ in range(window.draws):
        sample = [[v[i] for i in rng.integers(len(v), size=len(v)).tolist()] for v in bands]
        value = _loss(sample)
        if value is None:
            return {**result, "resampling": "nonpositive_baseline"}
        draws.append(value)
    return {**result, "resampling": "complete", "resampling_sd_ppm": stdev(draws)}


def compare(original: Document, current: Document, window: Window) -> Document:
    """Membership and outcome are exact. Numerical limits use the original as reference."""
    fields = {}
    for key in sorted(original.keys() | current.keys()):
        before, after = original.get(key), current.get(key)
        if key in {"loss_ppm", "resampling_sd_ppm"} and before is not None and after is not None:
            allowed = window.atol_ppm + window.rtol * abs(before)
            delta = abs(after - before)
            fields[key] = {
                "original": before,
                "replay": after,
                "allowed": allowed,
                "difference": delta if math.isfinite(delta) else "overflow",
                "passed": delta <= allowed,
            }
        elif key not in original or key not in current or before != after:
            fields[key] = {"original": before, "replay": after, "passed": False}
    return {"passed": all(item["passed"] for item in fields.values()), "fields": fields}


def changes(before: Document, after: Document) -> Document:
    return {
        k: {"before": before.get(k), "after": after.get(k)}
        for k in sorted(before.keys() | after.keys())
        if before.get(k) != after.get(k)
    }
