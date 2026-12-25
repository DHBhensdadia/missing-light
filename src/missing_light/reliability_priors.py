"""Sensitivity to externally specified prior odds and paired host assumptions."""

import math
from itertools import pairwise
from pathlib import Path

import numpy as np

from .contact_events import Flux
from .evidence import CaseError, Document, decode, digest, fields, number, read_input, text
from .physical_orbit import R_EARTH, R_SUN
from .reference import identifier

FACTORS = {"star_count", "binary_rate", "eccentricity", "dilution"}


def _ranking(raw: object) -> Document | None:
    if raw is None:
        return None
    spec = fields(raw, {"reference", "hypotheses", "alternatives"})
    source = text(spec["reference"], "prior source")
    models = spec["hypotheses"]
    variants = spec["alternatives"]
    if (
        not isinstance(models, list)
        or not 2 <= len(models) <= 12
        or not isinstance(variants, list)
        or not 1 <= len(variants) <= 12
    ):
        raise CaseError("Supply two to twelve hypotheses and one to twelve prior alternatives.")
    baseline: Document = {}
    for h in models:
        fields(h, {"id", "log_evidence", "weight"})
        key = identifier(h["id"])
        weight = number(h["weight"], "prior weight")
        log = number(h["log_evidence"], "log evidence")
        if key in baseline or not 0 < weight <= 1e12 or abs(log) > 1e6:
            raise CaseError("Check distinct hypotheses, positive weights and log evidence.")
        baseline[key] = math.log(weight) + log

    def order(scores: Document) -> Document:
        high = max(scores.values())
        values = {k: math.exp(v - high) for k, v in scores.items()}
        return dict(
            leaders=[k for k, v in scores.items() if high - v < 1e-10],
            shares={k: v / sum(values.values()) for k, v in values.items()},
        )

    original = order(baseline)
    changes = []
    names = set()
    for alternative in variants:
        fields(alternative, {"name", "factor", "multipliers"})
        name = text(alternative["name"], "scenario")
        if name in names or alternative["factor"] not in tuple(FACTORS):
            raise CaseError("Check the scenario name and sensitivity factor.")
        names.add(name)
        shifts = fields(alternative["multipliers"], set(baseline))
        slope = {}
        for k, m in shifts.items():
            scale = number(m, "odds multiplier")
            if not 1e-12 <= scale <= 1e12:
                raise CaseError("Use positive finite odds multipliers.")
            slope[k] = math.log(scale)

        def at(f: float, slopes: Document = slope) -> Document:
            return order({k: v + f * slopes[k] for k, v in baseline.items()})

        breaks = {0.0, 1.0}
        for first, a in baseline.items():
            for second, b in baseline.items():
                diff = slope[first] - slope[second]
                if diff and 0 < (b - a) / diff < 1:
                    breaks.add((b - a) / diff)
        regions: list[Document] = []
        cuts = sorted(breaks)
        for left, right in pairwise(cuts):
            leaders = at((left + right) / 2)["leaders"]
            if regions and regions[-1]["leaders"] == leaders:
                regions[-1]["stop"] = right
            else:
                regions.append(dict(start=left, stop=right, leaders=leaders))
        end = at(1)
        changes.append(
            dict(
                **alternative,
                **end,
                regions=regions,
                reversal=not set(original["leaders"]).intersection(end["leaders"]),
            )
        )
    return dict(reference=source, hypotheses=models, baseline=original, changes=changes)


def assumptions(path: Path | None, target: str, column: str) -> Document:
    if path is None:
        return dict(
            components=[dict(host="Unit flux", fraction=1.0, radius_solar=None, weight=1.0)],
            reference=None,
            ranking=None,
            sha256=None,
            state=Flux.resolve(column, "auto", None).state,
        )
    raw = read_input(path)
    data = fields(decode(raw), {"target", "reference", "state", "components", "ranking"})
    if data["target"] != target:
        raise CaseError("Match assumptions to the observed target.")
    components = data["components"]
    if not isinstance(components, list) or not 1 <= len(components) <= 256:
        raise CaseError("Supply one to 256 paired host rows.")
    for item in components:
        fields(item, {"host", "fraction", "radius_solar", "weight"})
        text(item["host"], "host", 80)
        f = number(item["fraction"], "fraction")
        flux = Flux.resolve(column, data["state"], [f, 0.0] if f != 1 else None)
        if (
            not 1e-6 <= number(item["radius_solar"], "radius") <= 1e4
            or not 1e-10 <= number(item["weight"], "weight") <= 1e10
            or f < 0.001
        ):
            raise CaseError("Check radius, light fraction and weight bounds.")
    if len({c["fraction"] for c in components}) > 4:
        raise CaseError("Limit the host table to four distinct dilution levels.")
    return dict(
        components=components,
        reference=text(data["reference"], "stellar source"),
        ranking=_ranking(data["ranking"]),
        sha256=digest(raw),
        state=flux.state,
    )


def budget(rows: list[Document], draws: dict[float, Document]) -> Document | None:
    """Exact weighted log variance, preserving each stellar pair and its geometry."""
    if any(r["fraction"] not in draws or r["radius_solar"] is None for r in rows):
        return None
    total = sum(r["weight"] for r in rows)
    groups: dict[str, list[tuple[float, float, float]]] = {}
    moments = np.zeros(3)
    second = np.zeros((3, 3))
    for r in rows:
        f = r["fraction"]
        k = draws[f]["k"]
        radius = r["radius_solar"] * R_SUN / R_EARTH
        data = np.column_stack(
            [
                np.log(k * math.sqrt(f)),
                np.full_like(k, math.log(radius)),
                np.full_like(k, -0.5 * math.log(f)),
            ]
        )
        mass = r["weight"] / total
        moments += mass * data.mean(axis=0)
        second += mass * (data.T @ data) / len(k)
        values = np.log(k * radius)
        groups.setdefault(r["host"], []).append((mass, float(values.mean()), float(values.var())))
    covariance = second - np.outer(moments, moments)
    mean = float(moments.sum())
    within = between = 0.0
    hosts = []
    for name, parts in groups.items():
        prob = sum(p[0] for p in parts)
        center = sum(w * m for w, m, _ in parts) / prob
        spread = sum(w * (v + (m - center) ** 2) for w, m, v in parts) / prob
        hosts.append(
            dict(host=name, weight=prob, geometric_mean_earth=math.exp(center), log_variance=spread)
        )
        within += prob * spread
        between += prob * (center - mean) ** 2
    return dict(
        terms=["apparent size", "stellar radius", "dilution"],
        covariance=covariance.tolist(),
        variance=within + between,
        within=within,
        between=between,
        diagonal=float(np.trace(covariance)),
        geometric_mean_earth=math.exp(mean),
        hosts=hosts,
    )
