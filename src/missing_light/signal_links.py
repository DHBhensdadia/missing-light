"""Compare uncertain ephemerides, preserving alternatives and direct evidence."""

import math
from itertools import combinations

import numpy as np

from .evidence import CaseError, Document
from .signal_inputs import Series, Sky
from .targets import _distance

type Pair = tuple[str, str]


def uncertainty(clock: Document, cycle: int) -> float:
    """Linear ephemeris error in minutes, in a nonnegative variance form."""
    epoch = clock["epoch_error_min"]
    drift = cycle * clock["period_error_s"] / 60
    rho = clock["correlation"]
    return math.hypot(epoch + rho * drift, drift * math.sqrt(1 - rho * rho))


def _timing(
    fast: Document,
    slow: Document,
    span: float,
    shift: dict[str, float],
    supported: dict[str, set[int]],
) -> Document:
    # Keep the same integer mapping across the entire common baseline.
    q, p = fast["period_days"], slow["period_days"]
    a = fast["day"] + q * shift.get(fast["target"], 0.0)
    b = slow["day"] + p * shift.get(slow["target"], 0.0)
    multiple = round(p / q)
    first = math.ceil(-b / p)
    last = math.ceil((span - b) / p) - 1
    count = max(0, last - first + 1)
    slack = 3 * min(fast["hours"], slow["hours"])
    period_sigma = math.hypot(slow["period_error_s"], multiple * fast["period_error_s"]) / 60
    drift = abs(p - multiple * q) * 1440
    out: Document = dict(
        fast=fast["id"],
        slow=slow["id"],
        multiple=multiple,
        period_difference_min=drift,
        period_sigma_min=period_sigma,
        floor_min=slack,
        predicted=count,
        state="different periods",
        matched=0,
        common=[],
        worst=None,
    )
    if multiple > 6 or drift > 3 * period_sigma + slack / max(1, count - 1):
        return out
    if count < 2:
        out["state"] = "short baseline"
        return out
    k = round((b + first * p - a) / q)
    if abs(b + first * p - a - k * q) * 1440 > 30 * min(fast["hours"], slow["hours"]):
        # A broad uncertainty cannot establish a link. Report it separately.
        sigma = math.hypot(uncertainty(slow, first), uncertainty(fast, k))
        out.update(
            state="imprecise"
            if 3 * sigma + slack > 30 * min(fast["hours"], slow["hours"])
            else "phase mismatch",
            worst=dict(
                slow_cycle=first,
                fast_cycle=k,
                offset_min=(b + first * p - a - k * q) * 1440,
                limit_min=3 * sigma + slack,
            ),
        )
        return out
    ambiguous = False
    worst = -1.0
    for j in range(first, last + 1):
        i = k + (j - first) * multiple
        lag = (b + j * p - a - i * q) * 1440
        err = math.hypot(uncertainty(slow, j), uncertainty(fast, i))
        limit = slack + 3 * err
        if limit > 30 * min(fast["hours"], slow["hours"]):
            ambiguous = True
        if abs(lag) / limit > worst:
            worst = abs(lag) / limit
            out["worst"] = dict(slow_cycle=j, fast_cycle=i, offset_min=lag, limit_min=limit)
        if abs(lag) <= limit and 0 <= a + i * q < span:
            out["matched"] += 1
            if i in supported[fast["id"]] and j in supported[slow["id"]]:
                out["common"].append([i, j])
    out["state"] = (
        "imprecise"
        if ambiguous
        else "phase mismatch"
        if worst > 1
        else "short baseline"
        if out["matched"] < 2
        else "compatible"
    )
    return out


def _axes(a: str, b: str, series: list[Series]) -> list[Document]:
    matches = []
    for x in series:
        if x.target != a or not x.info["pixel"]:
            continue
        for y in series:
            if y.target != b or y.key != x.key or not y.info["pixel"]:
                continue
            dx, dy = [abs(i - j) for i, j in zip(x.info["pixel"], y.info["pixel"], strict=True)]
            matches.append(
                dict(
                    detector=x.key,
                    column_delta=dx,
                    row_delta=dy,
                    shared_row=dy <= 1,
                    shared_column=dx <= 1,
                )
            )
    return matches


def _families(edges: list[Pair], hosts: dict[str, str]) -> tuple[list[list[str]], list[Pair]]:
    # Preserve an unresolved chain instead of silently merging A and C via B.
    components: list[set[str]] = []
    for a, b in edges:
        union = {a, b}
        parts = []
        for group in components:
            if union.isdisjoint(group):
                parts.append(group)
            else:
                union.update(group)
        components = [*parts, union]
    direct = {frozenset(e) for e in edges}
    families = []
    bridges: list[Pair] = []
    for component in components:
        if len({hosts[x] for x in component}) == len(component) and all(
            frozenset(pair) in direct for pair in combinations(component, 2)
        ):
            families.append(sorted(component))
        else:
            bridges.extend(pair for pair in edges if pair[0] in component)
    return sorted(families), sorted(bridges)


def _count(samples: list[int], observed: int) -> Document:
    return dict(
        observed=observed,
        draws=samples,
        mean=sum(samples) / len(samples),
        any_count=sum(n > 0 for n in samples),
        rank=(1 + sum(n >= observed for n in samples)) / (len(samples) + 1),
    )


def compare(
    clocks: list[Document],
    series: list[Series],
    sky: Sky,
    visits: list[Document],
    settings: Document,
    trials: int,
    seed: int,
) -> Document:
    span = settings["span"]
    radius = settings["radius_arcsec"]
    hosts = {r["id"]: r["target"] for r in clocks}
    supported: dict[str, set[int]] = {name: set() for name in hosts}
    for v in visits:
        event = v["event"]
        if (
            event["score"] is not None
            and event["score"] >= 3
            and not {"quality", "background", "pointing"}.intersection(event["triggers"])
        ):
            supported[v["id"]].add(v["cycle"])
    pairs = []
    edges = []
    eligible = []
    budget = 0
    for u, v in combinations(clocks, 2):
        if u["known"] and v["known"]:
            continue
        f, s = sorted((u, v), key=lambda r: r["period_days"])
        a, b = f["target"], s["target"]
        distance = _distance(sky[a], sky[b])
        pair = _timing(f, s, span, {}, supported)
        reference = f["known"] or s["known"]
        near = distance <= radius
        copied = (
            near
            and not reference
            and a != b
            and pair["state"] == "compatible"
            and len(pair["common"]) >= 2
        )
        if copied:
            edges.append((f["id"], s["id"]))
        axes = _axes(a, b, series) if a != b else []
        pair.update(
            arcsec=distance,
            nearby=near,
            same_target=a == b,
            axes=axes,
            reference=reference,
            edge=copied,
            chance_possible=True,
        )
        pairs.append(pair)
        # Phase translations can change the number of long cycles by one.
        if (
            a != b
            and pair["multiple"] <= 6
            and pair["period_difference_min"] <= 3 * pair["period_sigma_min"] + pair["floor_min"]
        ):
            eligible.append((f, s, near, reference))
            budget += 1 + int(span / s["period_days"])
    if budget * trials > 10_000_000:
        raise CaseError("Reduce the period-matched cohort, span or trial count.")
    groups, bridges = _families(edges, hosts)
    rng = np.random.default_rng(seed)
    names = sorted(set(hosts.values()))
    counts = []
    families = []
    alignments = []
    for _ in range(trials):
        shifts = {name: float(rng.uniform(-0.5, 0.5)) for name in names}
        trial = []
        near_count = 0
        for f, s, near, reference in eligible:
            result = _timing(f, s, span, shifts, supported)
            if result["state"] == "compatible" and near:
                near_count += 1
                if not reference and len(result["common"]) >= 2:
                    trial.append((f["id"], s["id"]))
        alignments.append(near_count)
        counts.append(len(trial))
        families.append(len(_families(trial, hosts)[0]))
    pairs.sort(
        key=lambda r: (
            not r["edge"],
            r["state"] != "compatible",
            not r["nearby"],
            r["arcsec"],
            r["fast"],
            r["slow"],
        )
    )
    aligned = sum(
        p["nearby"] and not p["same_target"] and p["state"] == "compatible" for p in pairs
    )
    return dict(
        pairs=pairs,
        groups=groups,
        bridges=bridges,
        shifts=dict(
            eligible=len(eligible),
            alignments=_count(alignments, aligned),
            edges=_count(counts, len(edges)),
            groups=_count(families, len(groups)),
        ),
    )
