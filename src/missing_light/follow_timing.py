"""Audit independent observers at shared cycles before revising a clock."""

from collections import defaultdict
from decimal import Decimal
from itertools import combinations
from math import hypot, sqrt

import numpy as np

from .evidence import CaseError, Document, fields, integer, text
from .night_clock import bounded, epoch, items


def pool(records: list[tuple[float, float]]) -> tuple[float, float, float]:
    w = [1 / e**2 for _, e in records]
    avg = sum(x * b for (x, _), b in zip(records, w, strict=True)) / sum(w)
    chi = sum(((x - avg) / e) ** 2 for x, e in records)
    return avg, sqrt(max(1.0, chi / max(1, len(w) - 1)) / sum(w)), chi


def timing(plan: Document) -> Document:
    fields(plan, {"format", "target", "kind", "clock", "reference", "predict_cycle", "records"})
    ref = fields(plan["reference"], {"pivot", "epoch", "period_days"})
    pivot = integer(ref["pivot"], "reference cycle", -1000000, 1000000)
    epoch(ref["epoch"])
    origin = Decimal(ref["epoch"])
    period = bounded(ref["period_days"], "period", 0.05, 10000)
    next_cycle = integer(plan["predict_cycle"], "prediction cycle", -1000000, 1000000)
    records: list[Document] = []
    groups: dict[int, list[Document]] = defaultdict(list)
    sources: set[str] = set()
    times: set[str] = set()
    observers = set()
    for value in items(plan["records"], "timings", 1, 512):
        r = fields(
            value,
            {
                "observer",
                "source",
                "telescope",
                "band",
                "comparisons",
                "cycle",
                "clock",
                "bjd_tdb",
                "sigma_min",
                "floor_min",
            },
        )
        if r["clock"] != "BJD_TDB":
            raise CaseError("Convert each measured centre to BJD_TDB first.")
        for label in ("observer", "source", "telescope", "band"):
            text(r[label], label, 120)
        for star in items(r["comparisons"], "comparison stars", 1, 100):
            text(star, "comparison")
        k = integer(r["cycle"], "cycle", -1000000, 1000000)
        epoch(r["bjd_tdb"])
        stamp = Decimal(r["bjd_tdb"])
        key = str(stamp.normalize())
        err = hypot(
            bounded(r["sigma_min"], "error", 0.0001, 10000),
            bounded(r["floor_min"], "independent floor", 0, 10000),
        )
        oc = float(stamp - origin - Decimal(str(period)) * (k - pivot)) * 1440
        reason = None
        if r["source"] in sources or key in times:
            reason = "Duplicate source or time"
        elif any(a["observer"] == r["observer"] for a in groups[k]):
            reason = "Repeated observer at cycle"
        row = dict(r, oc_min=oc, error_min=err, issue=reason)
        records.append(row)
        sources.add(r["source"])
        times.add(key)
        if not reason:
            groups[k].append(row)
            observers.add(r["observer"])
    duplicate = len(records) - sum(map(len, groups.values()))
    flags = []
    if duplicate:
        flags.append("Resolve duplicate submissions")
    if len(groups) < 3:
        flags.append("Need at least three distinct epochs")
    if next_cycle <= max(groups):
        raise CaseError("Choose a later prediction cycle.")
    epochs: list[Document] = []
    pairs: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
    for k, group in sorted(groups.items()):
        avg, err, chi = pool([(r["oc_min"], r["error_min"]) for r in group])
        epochs.append(dict(cycle=k, count=len(group), oc_min=avg, error_min=err, chi2=chi))
        for a, b in combinations(sorted(group, key=lambda row: row["observer"]), 2):
            diff = a["oc_min"] - b["oc_min"]
            sd = hypot(a["error_min"], b["error_min"])
            pairs[a["observer"], b["observer"]].append((diff, sd))
            if abs(diff) > 4 * sd:
                flags.append("Shared epoch disagreement")
    offsets = []
    connected = {min(observers)}
    for (first, second), rows in pairs.items():
        mu, se, chi = pool(rows)
        offsets.append(
            dict(first=first, second=second, count=len(rows), offset_min=mu, error_min=se, chi2=chi)
        )
        if len(rows) >= 2 and abs(mu) > 3 * se:
            flags.append("Systematic observer offset")
    for _ in observers:
        for pair, rows in pairs.items():
            if len(rows) >= 2 and connected.intersection(pair):
                connected.update(pair)
    if connected != observers:
        flags.append("Observers lack repeated shared epochs")
    if any(abs(r["oc_min"]) >= period * 720 for r in records):
        flags.append("Check cycle assignment")
    revision = None
    if len(epochs) >= 3:
        k0 = epochs[len(epochs) // 2]["cycle"]
        x = np.array([r["cycle"] - k0 for r in epochs])
        y = np.array([r["oc_min"] for r in epochs])
        noise = np.array([r["error_min"] for r in epochs])
        design = np.column_stack([np.ones(len(x)), x]) / noise[:, None]
        params, _, rank, _ = np.linalg.lstsq(design, y / noise, rcond=None)
        if rank < 2:
            raise CaseError("Timing fit is singular.")
        oc = y - params[0] - x * params[1]
        z = oc / noise
        chi = float(z @ z)
        dof = len(x) - 2
        if chi > 4 * dof or np.max(abs(z)) > 4:
            flags.append("Linear timing tension")
        cov = np.linalg.inv(design.T @ design) * max(1.0, chi / dof) / 1440**2
        new_epoch = (
            origin + Decimal(str(period)) * (k0 - pivot) + Decimal(str(float(params[0]))) / 1440
        )
        new_period = period + float(params[1]) / 1440
        if new_period <= 0:
            flags.append("Nonpositive fitted period")
        for row, dt, v in zip(epochs, oc, z, strict=True):
            row.update(residual_min=float(dt), z=float(v))
        diff = next_cycle - k0
        mid = new_epoch + Decimal(str(new_period)) * diff
        vec = np.array([1.0, diff])
        sigma = sqrt(float(vec @ cov @ vec))
        if 4 * sigma >= new_period:
            flags.append("Unresolved future cycle")
        if not flags:
            revision = dict(
                pivot=k0,
                epoch=format(new_epoch, ".13f"),
                period_days=new_period,
                covariance_days2=cov.tolist(),
                chi2=chi,
                dof=dof,
                prediction=dict(
                    cycle=next_cycle, bjd_tdb=format(mid, ".13f"), sigma_min=sigma * 1440
                ),
            )
    return dict(
        records=records,
        epochs=epochs,
        duplicates=duplicate,
        offsets=offsets,
        flags=list(dict.fromkeys(flags)),
        revision=revision,
    )
