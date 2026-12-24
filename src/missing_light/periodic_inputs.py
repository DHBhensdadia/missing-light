"""A bounded weighted series with a common TDB origin and explicit search limits."""

import math
from dataclasses import dataclass
from decimal import Context, Decimal, localcontext
from pathlib import Path
from statistics import median

import numpy as np

from .activity import Vector
from .evidence import (
    CaseError,
    Document,
    Observation,
    decode,
    digest,
    fields,
    integer,
    number,
    read_input,
)
from .trial_models import Orbit


def _range(value: object, label: str, low: float, high: float) -> tuple[float, float]:
    if not isinstance(value, list) or len(value) != 2:
        raise CaseError(f"Supply two bounds for {label}.")
    a, b = (number(v, label) for v in value)
    if not low <= a <= b <= high:
        raise CaseError(f"Check ordered {label} bounds between {low} and {high}.")
    return a, b


@dataclass(frozen=True)
class Limits:
    periods: tuple[float, float]
    hours: list[float]
    density: tuple[float, float]
    depth: tuple[float, float]
    drift: float
    threshold: float

    @classmethod
    def parse(cls, data: Document) -> "Limits":
        p = _range(data["period_days"], "period days", 0.05, 1000)
        rho = _range(data["density_g_cm3"], "density", 0.001, 1000)
        depth = _range(data["depth_ppm"], "depth ppm", 0.01, 1e6)
        drift = number(data["drift_fraction"], "drift fraction")
        score = number(data["threshold"], "threshold")
        hours = data["duration_hours"]
        if not isinstance(hours, list) or not 1 <= len(hours) <= 12:
            raise CaseError("Give one to twelve trial durations.")
        hours = sorted(number(v, "duration hours") for v in hours)
        if len(set(hours)) != len(hours) or not 0.01 <= hours[0] <= hours[-1] <= 240:
            raise CaseError("Choose distinct durations from 0.01 to 240 hours.")
        if not 0.01 <= drift <= 0.25 or not 0 < score <= 1e6 or p[0] == p[1]:
            raise CaseError("Check period span, drift fraction (0.01 to 0.25) and positive score.")
        return cls(p, hours, rho, depth, drift, score)

    def guide(self, p: float) -> list[float | None]:
        """Central circular duration envelope in hours for a small companion."""
        out: list[float | None] = []
        for rho in reversed(self.density):
            orbit = Orbit(p, 0, 0, 0, rho, 1)
            out.append(24 * orbit.duration if orbit.scaled_axis > 1 else None)
        return out

    def grid(self, span: float, n: int) -> list[Document]:
        p, stop = self.periods
        trials: list[Document] = []
        work = 0
        while True:
            guide = self.guide(p)
            shortest = min(self.hours[0], guide[0] or self.hours[0]) / 24
            cycles = math.ceil(span / p) + 1
            step = 2 * self.drift * shortest / cycles
            following = min(stop, p + step)
            available = [h for h in self.hours if h < 6 * p]
            phases = sum(math.ceil(6 * p * 24 / h) for h in available)
            work += n * len(available) + phases
            if len(trials) >= 12000 or work > 300_000_000 or phases > 150000 or cycles > 5000:
                raise CaseError(
                    "Narrow the search or split the time span. Grid exceeds local limits."
                )
            trials.append(
                dict(
                    period=p,
                    guide_hours=guide,
                    hours=available,
                    excluded_hours=[h for h in self.hours if h not in available],
                    drift_hours=12 * cycles * (following - p),
                )
            )
            if p >= stop:
                break
            p = following
        return trials


@dataclass
class Data:
    time: Vector
    flux: Vector
    weight: Vector
    exposure: Vector
    rows: list[Document]
    sectors: list[Document]
    origin: str
    span: float
    target: str
    spec: str
    limits: Limits
    unit: str


def load(path: Path) -> Data:
    raw = read_input(path)
    return prepare(path, decode(raw), digest(raw))


def prepare(path: Path, document: object, stamp: str) -> Data:
    spec = fields(
        document,
        {
            "sources",
            "period_days",
            "duration_hours",
            "density_g_cm3",
            "depth_ppm",
            "drift_fraction",
            "threshold",
        },
    )
    cfg = Limits.parse(spec)
    sources = spec["sources"]
    if not isinstance(sources, list) or not 1 <= len(sources) <= 16:
        raise CaseError("Supply one to sixteen prepared sectors.")
    with localcontext(Context(prec=60)):
        return _combine(path.parent, sources, cfg, stamp)


def _combine(root: Path, sources: list[Document], cfg: Limits, stamp: str) -> Data:
    sectors: list[Document] = []
    rows: list[Document] = []
    seen: set[Decimal] = set()
    identity = None
    total = 0
    for idx, entry in enumerate(sources):
        src = fields(entry, {"table", "exposure_s", "uncertainty_ppm", "mask"})
        if not isinstance(src["table"], str) or not isinstance(src["mask"], list):
            raise CaseError("Check the table path and list of masked cadences.")
        obs = Observation.parse(read_input(root / src["table"]))
        meta = obs.metadata
        key = (meta["target"], meta["flux_column"], meta["flux_unit"])
        if identity and identity != key:
            raise CaseError("Combine one target, column and unit.")
        identity = key
        if any(x["name"] == meta["observation"] for x in sectors):
            raise CaseError("Use one input per observing sector.")
        total += len(obs.samples)
        if total > 40000:
            raise CaseError("Use at most 40000 input samples.")
        mask = {integer(k, "mask cadence") for k in src["mask"]}
        if not mask.issubset(obs.samples):
            raise CaseError("Unknown masked cadence.")
        exp = number(src["exposure_s"], "exposure")
        if not 0.01 <= exp <= 86400:
            raise CaseError("Check exposure seconds.")
        errors = src["uncertainty_ppm"]
        if not isinstance(errors, list):
            errors = [errors] * len(obs.samples)
        if len(errors) != len(obs.samples):
            raise CaseError("Supply an uncertainty for every input row.")
        ref = Decimal(meta["reference_jd"])
        dates = []
        usable: list[Document] = []
        for sample, error in zip(obs.samples.values(), errors, strict=True):
            sigma = number(error, "uncertainty ppm")
            if not 0.01 <= sigma <= 1e6:
                raise CaseError("Check positive uncertainties in ppm.")
            if sample.time is None:
                continue
            date = ref + Decimal(sample.time)
            if date in seen:
                raise CaseError("Repeated TDB midpoint. Reconcile overlapping observations.")
            dates.append(date)
            seen.add(date)
            if sample.quality or sample.cadence in mask or sample.flux is None:
                continue
            usable.append(
                dict(
                    sector=idx,
                    cadence=str(sample.cadence),
                    row=str(sample.row),
                    jd=format(date, "f"),
                    offset=sample.time,
                    raw=sample.flux,
                    sigma=sigma,
                )
            )
        level = median(r["raw"] for r in usable) if usable else None
        if level is not None and (level <= 0 or not math.isfinite(level)):
            raise CaseError("Require a positive finite sector median.")
        for row in usable:
            value = row["raw"] / level
            if abs(value) > 1e5:
                raise CaseError("Check sector normalization.")
            row["ppm"] = (value - 1) * 1e6
            rows.append(row)
        sectors.append(
            dict(
                name=meta["observation"],
                column=meta["flux_column"],
                source=obs.fingerprint,
                exposure_s=exp,
                baseline=level,
                used=len(usable),
                masked=sorted(map(str, mask)),
                excluded=len(obs.samples) - len(usable),
                start=min(dates) if dates else None,
                stop=max(dates) if dates else None,
            )
        )
    assert identity is not None
    zero = min(seen, default=Decimal(0))
    span = float(max(seen, default=zero) - zero)
    if span > 10000:
        raise CaseError("Use a time span up to 10000 days.")
    for sector in sectors:
        for k in ("start", "stop"):
            if sector[k] is not None:
                sector[k] = float(sector[k] - zero)
    rows.sort(key=lambda r: Decimal(r["jd"]))
    for row in rows:
        row["day"] = float(Decimal(row["jd"]) - zero)

    def column(name: str) -> Vector:
        return np.asarray([r[name] for r in rows], dtype=float)

    t = column("day")
    lengths = np.asarray([sectors[r["sector"]]["exposure_s"] / 86400 for r in rows])
    if len(rows) > 1 and np.any(np.diff(t) < (lengths[1:] + lengths[:-1]) * 0.4995):
        raise CaseError("Overlapping exposure intervals. Check integration times.")
    return Data(
        t,
        column("ppm"),
        1 / column("sigma") ** 2,
        lengths,
        rows,
        sectors,
        format(zero, "f"),
        span,
        identity[0],
        stamp,
        cfg,
        identity[2],
    )
