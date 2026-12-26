"""Screening and review are separate decisions. Audit the rejected set without replacement."""

import math
import random
from itertools import groupby
from time import perf_counter

from .evidence import Document, integer
from .pixel_inputs import bounded
from .survey_signals import fit, screen, unusual


def population_interval(n: int, sample: int, hits: int) -> list[int]:
    """Equal-tailed 95% confidence set for the unknown count in a finite population."""
    if not sample:
        return [0, n]
    total = math.comb(n, sample)

    def lower(k: int) -> int:
        if k == 0:
            return 0
        lo, hi = k, n - sample + k
        while lo < hi:
            mid = (lo + hi) // 2
            tail = sum(
                math.comb(mid, j) * math.comb(n - mid, sample - j)
                for j in range(k, min(sample, mid) + 1)
            )
            if tail * 40 >= total:
                hi = mid
            else:
                lo = mid + 1
        return lo

    return [lower(hits), n - lower(sample - hits)]


def workload(records: list[Document], budget: int, uniform: bool) -> Document:
    n = len(records)
    known = sum(r["truth"] is not None for r in records)
    positives = sum(r["truth"] == "positive" for r in records)
    ordered = sorted(
        (r for r in records if r["fit"] and (uniform or r["route"] == "pass")),
        key=lambda r: -r["fit"]["score"],
    )
    entered = retained = unknown = 0

    def point(cut: float | None) -> Document:
        return dict(
            cut=cut,
            reviews=entered,
            per_thousand=1000 * entered / n,
            retained=retained,
            missed=positives - retained,
            missed_per_thousand=1000 * (positives - retained) / n,
            recall=retained / positives if positives else None,
            unknown=unknown,
            unknown_outside=n - known - unknown,
            saved=n - entered,
        )

    points = [point(None)]
    for value, block in groupby(ordered, key=lambda row: row["fit"]["score"]):
        for row in block:
            entered += 1
            retained += row["truth"] == "positive"
            unknown += row["truth"] is None
        points.append(point(value))
    choice = max(i for i, p in enumerate(points) if p["reviews"] <= budget)
    return dict(
        points=points,
        choice=choice,
        budget=budget,
        positives=positives,
        known=known,
        order=[r["id"] for r in ordered],
    )


def evaluate(
    d: Document, *, gate: float, audit: int, budget: int, seed: int, benchmark: bool
) -> Document:
    gate = bounded(gate, "fast threshold", 0, 1e5)
    integer(seed, "seed", 0, 2**32 - 1)
    integer(audit, "audit size", 0, 2500)
    integer(budget, "review limit", 0, 2500)
    records = d["records"]
    rejected = []
    start = perf_counter()
    for r in records:
        score = screen(r["flux"])
        r.update(fast=score, fit=None)
        if score is None:
            r["route"] = "unsupported"
        elif score >= gate:
            r["route"] = "pass"
        else:
            r["route"] = "skipped"
            rejected.append(r)
    n = len(rejected)
    draw = random.Random(seed).sample(rejected, min(n, audit))
    for r in draw:
        r["route"] = "audit"
    checks = [r for r in records if r["route"] in ("pass", "audit")]
    for r in checks:
        r["fit"] = fit(r["flux"], d["method"])
    elapsed = perf_counter() - start
    valid = [r for r in records if r["fast"] is not None]
    saved = n - len(draw)
    uniform = None
    if benchmark:
        start = perf_counter()
        for r in valid:
            result = fit(r["flux"], d["method"])
            if r["fit"] is not None and r["fit"] != result:
                raise ValueError("The uniform rerun disagrees with a selected fit.")
            r["fit"] = result
        uniform = perf_counter() - start

    def high(r: Document) -> bool:
        return bool(r["fit"]["score"] >= d["threshold"])

    hits = sum(map(high, draw))
    exact = sum(map(high, rejected)) if benchmark else None
    summary = dict(
        seed=seed,
        gate=gate,
        supported=len(valid),
        rejected=n,
        passed=len(valid) - n,
        requested=audit,
        sampled=len(draw),
        hits=hits,
        sample_ids=[r["id"] for r in draw],
        estimate=n * hits / len(draw) if draw else (None if n else 0),
        interval=population_interval(n, len(draw), hits),
        actual_high=exact,
        high_ids=[r["id"] for r in rejected if r["fit"] and high(r)],
        skipped_fits=saved,
        saved_fraction=saved / len(valid) if valid else None,
        positive_rejects=sum(r["truth"] == "positive" for r in rejected),
        unknown_rejects=sum(r["truth"] is None for r in rejected),
        unsupported_positive=sum(r["truth"] == "positive" and r["fast"] is None for r in records),
        positive_high_rejects=sum(r["truth"] == "positive" and high(r) for r in rejected)
        if benchmark
        else None,
        selective_seconds=elapsed,
        uniform_seconds=uniform,
    )
    return dict(
        release=d,
        screening=summary,
        novelty=unusual(records),
        workload=workload(records, budget, False),
        uniform=workload(records, budget, True) if benchmark else None,
    )
