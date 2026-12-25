"""Validate a single-band comparison without reading any held-out measurement."""

from dataclasses import dataclass
from decimal import Decimal

import numpy as np

from .evidence import CaseError, Document, decimal_days, fields, integer, text
from .pixel_inputs import Array, bounded
from .reference import identifier, rows, star
from .trial_models import overlap

FAMILIES = ("planet", "binary", "hierarchical", "background")
IDENTITY = {"visit", "sector", "mask", "mid_jd"}
CELLS = 1024


@dataclass(frozen=True)
class Visit:
    identity: Document
    response: Array
    covariance: Array
    observed: Array | None


@dataclass(frozen=True)
class Scenario:
    spec: Document
    host: int
    radius: Array
    losses: Array


@dataclass(frozen=True)
class Study:
    spec: Document
    hosts: list[str]
    training: Visit
    designs: list[Visit]
    models: list[Scenario]
    calibration: int


def _triple(value: object, limit: float) -> list[float]:
    if not isinstance(value, list) or len(value) != 3:
        raise CaseError("Expected a vector of three components.")
    return [bounded(x, "component", -limit, limit) for x in value]


def observation(value: object) -> Array:
    y = np.array(_triple(value, 1e6))
    if y[0] >= 1e6:
        raise CaseError("Measured loss must leave a positive baseline.")
    return y


def _visit(value: object, hosts: list[str], training: bool = False) -> Visit:
    expected = IDENTITY | {"response", "covariance"}
    v = fields(value, expected | {"observed"} if training else expected)
    identifier(v["visit"])
    identifier(v["mask"])
    integer(v["sector"], "sector", 1, 10000)
    bounded(float(decimal_days(v["mid_jd"], "midpoint")), "BJD TDB", 2000000, 3000000)
    response = fields(v["response"], set(hosts))
    a = np.array([_triple(response[h], 1e12) for h in hosts])
    if (
        np.any((a[:, 0] != 0) & (a[:, 0] < 1e-12))
        or a[:, 0].sum() <= 0
        or np.max(abs(a[:, 1:])) > 1000
    ):
        raise CaseError("Supply nonnegative captured rates and bounded pixel centres.")
    cov = np.array([_triple(r, 1e12) for r in rows(v["covariance"], "joint covariance")])
    if cov.shape != (3, 3) or not np.array_equal(cov, cov.T) or min(cov.diagonal()) < 1e-10:
        raise CaseError("Use a symmetric three-channel covariance with positive variances.")
    scale = np.sqrt(cov.diagonal())
    if np.linalg.eigvalsh(cov / np.outer(scale, scale))[0] < 1e-6:
        raise CaseError("Provide a well-conditioned positive definite correlation matrix.")
    return Visit(
        {k: v[k] for k in IDENTITY}, a, cov, observation(v["observed"]) if training else None
    )


def _scenario(item: object, hosts: list[str]) -> Scenario:
    row = fields(
        item,
        {"name", "host", "family", "prior", "constraint", "k_min", "k_max", "impact", "brightness"},
    )
    text(row["name"], "scenario", 80)
    if row["family"] not in FAMILIES or row["host"] not in hosts:
        raise CaseError("Use a named field star and a supported scenario family.")
    bounded(row["prior"], "scenario prior", 1e-12, 1e12)
    bounded(row["constraint"], "independent constraint", 0, 1)
    lo = bounded(row["k_min"], "smallest radius ratio", 0.0001, 0.999)
    hi = bounded(row["k_max"], "largest radius ratio", lo, 1.0)
    b = bounded(row["impact"], "impact", 0, 2)
    j = bounded(row["brightness"], "surface brightness ratio", 0, 100)
    if hi == lo or b >= 1 + lo or (row["family"] == "planet" and j != 0):
        raise CaseError("Use a nonempty eclipsing radius range and a dark planet.")
    # Midpoint quadrature over a prior uniform in occulting area.
    area = lo**2 + (np.arange(CELLS) + 0.5) * (hi**2 - lo**2) / CELLS
    radius = np.sqrt(area)
    blocked = area if b + hi <= 1 else np.array([overlap(b, float(k)) for k in radius])
    return Scenario(row, hosts.index(row["host"]), radius, blocked / (1 + j * area))


def prepare(value: object) -> Study:
    if isinstance(value, dict):
        value = {"controls": None, **value}
    cfg = fields(
        value,
        {
            "target",
            "band",
            "source",
            "simulated",
            "period_days",
            "training",
            "designs",
            "scenarios",
            "calibration",
            "sigma_mag",
            "controls",
        },
    )
    controls = cfg["controls"]
    if controls is not None:
        c = fields(controls, {"source", "maxima"})
        text(c["source"], "noise control source")
        maxima = rows(c["maxima"], "null maxima")
        if not 1 <= len(maxima) <= 10000:
            raise CaseError("Supply one to 10000 independent noise-control maxima.")
        for x in maxima:
            bounded(x, "null maximum", 0, 1e30)
    text(cfg["band"], "band", 40)
    text(cfg["source"], "source")
    if type(cfg["simulated"]) is not bool:
        raise CaseError("Declare whether the study is simulated.")
    period = bounded(cfg["period_days"], "period", 0.01, 36525)
    v = cfg["training"]
    if not isinstance(v, dict) or not isinstance(v.get("response"), dict):
        raise CaseError("Supply the training field response.")
    hosts = sorted(v["response"])
    if (
        not 1 <= len(hosts) <= 32
        or any(star(x) != x for x in hosts)
        or len({x.casefold() for x in hosts}) != len(hosts)
        or cfg["target"] not in hosts
        or cfg["calibration"] not in hosts
    ):
        raise CaseError("Use one to 32 canonical star IDs including target and calibration star.")
    bounded(cfg["sigma_mag"], "calibration error", 0.00001, 2)
    train = _visit(v, hosts, True)
    designs = rows(cfg["designs"], "designs")
    if not 1 <= len(designs) <= 12:
        raise CaseError("Plan one to twelve independent follow-up choices.")
    seen = {v["visit"]}
    visits = []
    for entry in designs:
        future = _visit(entry, hosts)
        key = future.identity["visit"]
        cycles = float(Decimal(future.identity["mid_jd"]) - Decimal(v["mid_jd"])) / period
        if key in seen or cycles < 0.99 or abs(cycles - round(cycles)) > 0.01:
            raise CaseError("Each design needs a unique ID and a later cycle of this clock.")
        seen.add(key)
        visits.append(future)
    items = rows(cfg["scenarios"], "scenarios")
    if not 2 <= len(items) <= 16:
        raise CaseError("Supply two to sixteen competing physical scenarios.")
    models = [_scenario(row, hosts) for row in items]
    if len({m.spec["name"].casefold() for m in models}) != len(models):
        raise CaseError("Give every scenario a distinct name.")
    if not any(m.spec["constraint"] for m in models):
        raise CaseError("All scenarios are excluded by external constraints.")
    return Study(cfg, hosts, train, visits, models, hosts.index(cfg["calibration"]))


def reveal(study: Study, value: object) -> tuple[int, Array | None, str]:
    record = fields(value, IDENTITY | {"target", "band", "simulated", "observed", "source"})
    source = text(record["source"], "measurement source")
    integer(record["sector"], "sector", 1, 10000)
    if record["simulated"] is not study.spec["simulated"] or any(
        record[k] != study.spec[k] for k in ("target", "band")
    ):
        raise CaseError("Target, passband or measurement origin changed.")
    for i, v in enumerate(study.designs):
        if all(record[k] == v.identity[k] for k in IDENTITY):
            return (
                i,
                observation(record["observed"]) if record["observed"] is not None else None,
                source,
            )
    raise CaseError("Observation does not match a frozen visit, sector, mask and midpoint.")
