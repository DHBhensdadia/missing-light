"""Closed survey design and work limits for a local population study."""

import itertools
import math

from .evidence import CaseError, Document, fields, integer, text
from .night_clock import bounded, items


def _names(rows: list[object], key: str) -> set[str]:
    names = set()
    for row in rows:
        name = text(row.get(key) if isinstance(row, dict) else None, key, 80)
        if name.strip() != name or name.casefold() in names:
            raise CaseError(f"Use distinct {key} values without outer whitespace.")
        names.add(name.casefold())
    return names


def _axis(plan: Document, key: str, size: int, low: float, high: float) -> int:
    axis = [bounded(x, key, low, high) for x in items(plan[key], key, size, 13)]
    if any(b / a < 1.001 for a, b in itertools.pairwise(axis)):
        raise CaseError(f"Increase {key} edges by at least 0.1% each.")
    return len(axis) - 1


def validate(value: object) -> Document:
    plan = fields(
        value,
        set(
            [
                "format",
                "kind",
                "title",
                "seed",
                "draws",
                "selection",
                "calibration",
                "reliability",
                "period_days",
                "radius_earth",
                "gap_index",
                "groups",
                "candidates",
                "forecast",
            ]
        ),
    )
    if plan["format"] != "population/1" or plan["kind"] not in ("simulation", "observation"):
        raise CaseError("Specify a population/1 simulation or observation.")
    for key in ("title", "selection", "calibration", "reliability"):
        text(plan[key], key)
    integer(plan["seed"], "seed", 0, 2**32 - 1)
    draws = integer(plan["draws"], "draws", 256, 4096)
    n = _axis(plan, "period_days", 2, 0.3, 3000)
    m = _axis(plan, "radius_earth", 4, 0.1, 30)
    integer(plan["gap_index"], "gap_index", 1, m - 2)
    groups = items(plan["groups"], "stellar groups", 1, 12)
    _names(groups, "name")
    if n * m * len(groups) * draws > 1_000_000:
        raise CaseError("Reduce the grid, group count or draws.")
    names = set()
    for item in groups:
        g = fields(
            item,
            set(
                [
                    "name",
                    "eligible",
                    "searched",
                    "mass_sun",
                    "radius_sun",
                    "mass_log_sd",
                    "radius_log_sd",
                    "conditioning",
                    "recovery",
                    "error_log_sd",
                    "wrong_host",
                    "radius_factor",
                ]
            ),
        )
        names.add(g["name"])
        parent = integer(g["eligible"], "eligible", 1, 10**10)
        integer(g["searched"], "searched", 1, parent)
        bounded(g["mass_sun"], "mass_sun", 0.06, 10)
        bounded(g["radius_sun"], "radius_sun", 0.08, 25)
        for key in ("mass_log_sd", "radius_log_sd", "error_log_sd"):
            bounded(g[key], key, 0, 0.5)
        bounded(g["wrong_host"], "wrong_host", 0, 1)
        bounded(g["radius_factor"], "radius_factor", 0.1, 10)
        if g["conditioning"] not in ("given_transit", "isotropic"):
            raise CaseError("Is recovery given_transit or isotropic?")
        for pair in items(g["recovery"], "period-major recovery grid", n * m, n * m):
            if pair is not None:
                k, t = items(pair, "recovered and injected", 2, 2)
                integer(k, "recovered", 0, integer(t, "injected", 1, 10**9))
    candidates = items(plan["candidates"], "candidates", 0, min(30000, 12_000_000 // draws))
    _names(candidates, "id")
    for obj in candidates:
        c = fields(obj, {"id", "period_days", "reliability", "hosts"})
        bounded(c["period_days"], "period_days", 0.01, 100000)
        bounded(c["reliability"], "reliability", 0, 1)
        weights = []
        for alternative in items(c["hosts"], "hosts", 1, 8):
            host = fields(alternative, {"group", "probability", "radius_earth", "error_log_sd"})
            if host["group"] not in names:
                raise CaseError("Unknown stellar group.")
            weights.append(bounded(host["probability"], "probability", 1e-12, 1))
            bounded(host["radius_earth"], "radius_earth", 0.01, 1000)
            bounded(host["error_log_sd"], "error_log_sd", 0, 1)
        if abs(sum(weights) - 1) > 1e-10:
            raise CaseError("Conditional host probabilities must sum to one.")
    if plan["forecast"] is not None:
        _forecast(plan["forecast"], names, draws)
    return plan


def _forecast(value: object, names: set[str], draws: int) -> None:
    f = fields(value, {"cohort", "current", "extensions", "snr", "min_events"})
    bounded(f["snr"], "snr", 0.1, 1000)
    integer(f["min_events"], "min_events", 1, 100)
    work = 0.0
    members = 0
    frequency = 0.0
    for row in items(f["cohort"], "cohort", 1, 256):
        planet = fields(row, {"group", "count", "period_days", "radius_earth", "activity_ppm"})
        if planet["group"] not in names:
            raise CaseError("Unknown cohort group.")
        count = integer(planet["count"], "count", 1, 10000)
        bounded(planet["activity_ppm"], "activity_ppm", 0, 1e7)
        members += count
        frequency += count / bounded(planet["period_days"], "period_days", 0.3, 3000)
        bounded(planet["radius_earth"], "radius_earth", 0.1, 30)
    if members * draws > 4_000_000:
        raise CaseError("Reduce forecast size or draws.")
    extensions = items(f["extensions"], "extensions", 1, 6)
    _names(extensions, "name")
    for extension in extensions:
        fields(extension, {"name", "blocks"})
    end = 0.0
    for i, blocks in enumerate([f["current"], *[x["blocks"] for x in f["extensions"]]]):
        last = end
        for row in items(blocks, "blocks", 1, 32):
            block = fields(
                row,
                set(
                    [
                        "start",
                        "end",
                        "cadence_min",
                        "exposure_min",
                        "duty",
                        "white_ppm",
                    ]
                ),
            )
            start = bounded(block["start"], "start", last, 100000)
            last = bounded(block["end"], "end", start, 100000)
            cadence = bounded(block["cadence_min"], "cadence_min", 0.1, 1440)
            bounded(block["exposure_min"], "exposure_min", 0.1, cadence)
            if (last - start) * 1440 < cadence - 1e-8:
                raise CaseError("Each block needs at least one full cadence.")
            bounded(block["duty"], "duty", 0, 1)
            bounded(block["white_ppm"], "white_ppm", 0.01, 1e7)
            work += members * 2 + frequency * (last - start)
        if i == 0:
            end = last
    if math.ceil(work) * draws > 150_000_000:
        raise CaseError("Reduce the forecast calendar, stars or draws.")
