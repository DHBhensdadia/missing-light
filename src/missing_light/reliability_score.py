"""Blind, exact-first association and stratified interval recovery."""

import math
from collections import Counter, defaultdict
from functools import cache
from pathlib import Path
from statistics import fmean

from .evaluation import Alert, Sequence
from .evidence import CaseError, Document, decode, digest, fields, number
from .reference import identifier, quantity

PARAMETERS = {"period_days", "duration_hours", "depth_ppm", "k", "b", "radius_earth", "axis"}
type Score = tuple[int, int, int]


def _indexed(raw: object, limit: int) -> Document:
    if not isinstance(raw, list) or len(raw) > limit:
        raise CaseError(f"Expected a list of up to {limit} records.")
    out: Document = {}
    for row in raw:
        if not isinstance(row, dict):
            raise CaseError("Expected a named record.")
        name = identifier(row.get("id"))
        if name in out:
            raise CaseError("Duplicate record identifier.")
        out[name] = row
    return dict(sorted(out.items()))


def _assignment(edges: list[dict[int, Document]]) -> list[set[int]]:
    """Walk all optimal paths in the bit-mask assignment DAG, retaining ties."""

    @cache
    def solve(i: int, taken: int) -> tuple[Score, list[int]]:
        if i == len(edges):
            return (0, 0, 0), []
        best, _ = solve(i + 1, taken)
        choices = [-1]
        for j, edge in edges[i].items():
            if taken & (1 << j):
                continue
            a, b, c = solve(i + 1, taken | (1 << j))[0]
            timing = abs(edge["first_error_s"]) + abs(edge["last_error_s"])
            value = (a + int(edge["kind"] == "exact"), b + 1, c - round(timing * 1e6))
            if value > best:
                best, choices = value, [j]
            elif value == best:
                choices.append(j)
        return best, choices

    opt: list[set[int]] = []
    states = {0}
    for i in range(len(edges)):
        allowed: set[int] = set()
        following = set()
        for used in states:
            for candidate in solve(i, used)[1]:
                allowed.add(candidate)
                following.add(used if candidate == -1 else used | (1 << candidate))
        opt.append(allowed)
        states = following
    solve.cache_clear()
    return opt


def _parameters(values: object, intervals: bool) -> Document:
    if not isinstance(values, dict) or not values.keys() <= PARAMETERS:
        raise CaseError("Unknown measurement. Check parameter names and units.")
    for key, value in values.items():
        if intervals:
            if not isinstance(value, list) or len(value) != 3:
                raise CaseError("Expected a lower, central and upper estimate.")
            lo, mid, hi = [number(x, key) for x in value]
        else:
            lo = mid = hi = number(value, key)
        if not -1e12 <= lo <= mid <= hi <= 1e12:
            raise CaseError("Invalid measurement or interval order.")
    return values


def _predictions(data: Document) -> Document:
    fields(data, {"study", "method", "cases"})
    identifier(data["study"])
    identifier(data["method"])
    targets = _indexed(data["cases"], 500)
    if not targets:
        raise CaseError("Supply at least one target.")
    for name, row in targets.items():
        fields(row, {"id", "alerts"})
        alerts = _indexed(row["alerts"], 10)
        for pred in alerts.values():
            fields(pred, {"id", "epoch_bjd", "period_days", "estimates"})
            p = quantity(pred["period_days"], "trial period", positive=True)
            pred["clock"] = Alert(pred["id"], name, quantity(pred["epoch_bjd"], "epoch"), p, False)
            estimates = _parameters(pred["estimates"], True)
            if "period_days" in estimates and not math.isclose(
                float(p), estimates["period_days"][1], rel_tol=1e-10
            ):
                raise CaseError("Match the reported period to the candidate clock.")
        targets[name] = list(alerts.values())
    return targets


def _target(row: Document, alerts: list[Document]) -> Document:
    fields(row, {"id", "noise", "start_bjd", "end_bjd", "signals"})
    start = quantity(row["start_bjd"], "start")
    end = quantity(row["end_bjd"], "end")
    if end <= start:
        raise CaseError("Check the observation span.")
    noise = identifier(row["noise"])
    signals = list(_indexed(row["signals"], 10).values())
    edges: list[dict[int, Document]] = []
    possible: set[int] = set()
    entries = []
    for s in signals:
        fields(
            s, {"id", "known", "geometry", "epoch_bjd", "period_days", "duration_hours", "values"}
        )
        p = quantity(s["period_days"], "period", positive=True)
        epoch = quantity(s["epoch_bjd"], "epoch")
        hours = quantity(s["duration_hours"], "duration", positive=True)
        if hours >= 6 * p or type(s["known"]) is not bool:
            raise CaseError("Check signal duration and truth status.")
        first = epoch + math.ceil((start - epoch) / p) * p
        seq = Sequence(first, p, math.floor((end - first) / p), hours / 96)
        values = _parameters(s["values"], False)
        for key, x in [("period_days", p), ("duration_hours", hours)]:
            if key in values and not math.isclose(float(x), values[key], rel_tol=1e-10):
                raise CaseError("Conflicting signal truth.")
            values[key] = float(x)
        options = {j: edge for j, a in enumerate(alerts) if (edge := seq.match(a["clock"]))}
        status = "uncertain" if not s["known"] else "short span" if seq.steps < 1 else "missed"
        if status == "uncertain":
            possible.update(options)
        edges.append(options if status == "missed" else {})
        entries.append(
            dict(
                signal=s["id"],
                geometry=identifier(s["geometry"]),
                noise=noise,
                status=status,
                candidates=[dict(alert=alerts[j]["id"], **edge) for j, edge in options.items()],
                values=values,
                errors={},
            )
        )
    used = set()
    tied = set()
    for i, choices in enumerate(_assignment(edges)):
        entry = entries[i]
        if len(choices) > 1:
            entry["status"] = "ambiguous"
            tied.update(choices)
            continue
        j = next(iter(choices))
        if j < 0:
            continue
        used.add(j)
        pred = alerts[j]
        kind = edges[i][j]["kind"]
        entry.update(alert=pred["id"], status="exact" if kind == "exact" else "harmonic", kind=kind)
        if kind == "exact":
            for key, true in entry["values"].items():
                if key in pred["estimates"]:
                    lo, mid, hi = pred["estimates"][key]
                    entry["errors"][key] = dict(
                        error=mid - true, covered=lo <= true <= hi, bounds=[lo, mid, hi]
                    )
    outcomes = [
        dict(
            id=a["id"],
            status="assigned"
            if i in used
            else "ambiguous"
            if i in tied
            else "uncertain"
            if i in possible
            else "unmatched",
        )
        for i, a in enumerate(alerts)
    ]
    return dict(id=row["id"], noise=noise, signals=entries, alerts=outcomes)


def _summary(entries: list[Document]) -> Document:
    counts = Counter(e["status"] for e in entries)
    eligible = [e for e in entries if e["status"] not in ("uncertain", "short span")]
    metrics = {}
    for key in sorted({k for e in eligible for k in e["values"]}):
        truth = [e for e in eligible if key in e["values"]]
        pairs = [e["errors"][key] for e in truth if key in e["errors"]]
        hits = sum(p["covered"] for p in pairs)
        metrics[key] = dict(
            truth=len(truth),
            measured=len(pairs),
            covered=hits,
            unmeasured=len(truth) - len(pairs),
            bias=fmean(p["error"] for p in pairs) if pairs else None,
            mae=fmean(abs(p["error"]) for p in pairs) if pairs else None,
            coverage=hits / len(pairs) if pairs else None,
            recovered_and_covered=hits / len(truth),
        )
    return dict(counts=dict(counts), eligible=len(eligible), parameters=metrics)


def score(predictions: Path, answers: Path) -> Document:
    from .evidence import read_input

    raw = read_input(predictions)
    submission = decode(raw)
    targets = _predictions(submission)
    truth = read_input(answers)
    key = fields(decode(truth), {"study", "submission_sha256", "level", "cases"})
    if key["study"] != submission["study"] or key["submission_sha256"] != digest(raw):
        raise CaseError("Answers do not match the frozen submission and study.")
    level = number(key["level"], "interval mass")
    cases = _indexed(key["cases"], 500)
    if not 0 < level < 1 or cases.keys() != targets.keys():
        raise CaseError("Supply matching target IDs, including empty lists, and interval mass.")
    results = [_target(row, targets[name]) for name, row in cases.items()]
    groups: dict[tuple[str, str], list[Document]] = defaultdict(list)
    signals = [s for r in results for s in r["signals"]]
    for s in signals:
        groups[s["noise"], s["geometry"]].append(s)
    return dict(
        status="scored frozen predictions",
        study=key["study"],
        method=submission["method"],
        submission_sha256=digest(raw),
        answers_sha256=digest(truth),
        level=level,
        cases=results,
        overall=_summary(signals),
        alerts=dict(Counter(a["status"] for r in results for a in r["alerts"])),
        strata=[dict(noise=n, geometry=g, **_summary(v)) for (n, g), v in sorted(groups.items())],
    )
