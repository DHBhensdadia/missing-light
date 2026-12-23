"""Audit original order and measure the union of losses on a declared cadence grid."""

import itertools
from collections import Counter, defaultdict
from decimal import Decimal

from .evidence import CaseError, Document, fields, integer, text

TESS_BITS = (
    "attitude tweak",
    "safe mode",
    "coarse point",
    "Earth point",
    "argabrightening",
    "wheel desaturation",
    "aperture cosmic ray",
    "pipeline manual exclusion",
    "discontinuity",
    "impulsive outlier",
    "collateral cosmic ray",
    "stray light",
    "scattered light exclusion",
    "planet search exclusion",
    "calibration exclusion",
    "insufficient correction targets",
)


def _order(rows: list[Document], seconds: float, has_cadence: bool) -> Document:
    seen: dict[str, dict[object, int]] = {"time": {}, "cadence": {}, "native_time": {}}
    previous: Document | None = None
    duplicates = []
    reversals = []
    changes = []
    for row in rows:
        for field, values in seen.items():
            value = row[field]
            if value is None:
                continue
            key = Decimal(value)
            if key in values:
                duplicates.append({"field": field, "rows": [values[key], row["row"]]})
            else:
                values[key] = row["row"]
        if row["native_time"] is None:
            continue
        if previous:
            step = row["cadence"] - previous["cadence"] if has_cadence else 1
            axis = (
                "time"
                if row["time"] is not None and previous["time"] is not None
                else "native_time"
            )
            dt = float((Decimal(row[axis]) - Decimal(previous[axis])) * 86400)
            pair = [previous["row"], row["row"]]
            if dt < 0 or step < 0:
                reversals.append(pair)
            if step > 0 and abs(dt - step * seconds) > max(0.001, 0.01 * step * seconds):
                changes.append({"rows": pair, "expected_s": step * seconds, "observed_s": dt})
        previous = row
    return {
        "duplicates": duplicates,
        "reversals": reversals,
        "interval_changes": changes,
        "out_of_order": has_cadence
        and any(b["cadence"] < a["cadence"] for a, b in itertools.pairwise(rows)),
        "normalizations": sorted({r["normalization"] for r in rows}),
    }


def _causes(row: Document, tess: bool) -> set[str]:
    reasons = set(row["issues"])
    quality = row["quality"]
    if quality:
        reasons.add("quality")
        if tess:
            reasons.update(name for bit, name in enumerate(TESS_BITS) if quality & (1 << bit))
            if quality >> len(TESS_BITS):
                reasons.add("unknown TESS flag")
    if row["native_time"] is None:
        reasons.add("missing time")
    if row["flux"] is None:
        reasons.add("missing flux")
    return reasons


def audit(
    rows: list[Document],
    seconds: float,
    tess: bool,
    drop: dict[int, str],
    reorder: bool,
    events: list[Document],
    has_cadence: bool,
) -> tuple[Document, list[Document]]:
    for key, reason in drop.items():
        integer(key, "excluded row", 0, len(rows) - 1)
        text(reason, "exclusion reason")
    by_slot: dict[int, list[Document]] = defaultdict(list)
    for row in rows:
        by_slot[row["cadence"]].append(row)
    low, high = min(by_slot), max(by_slot)
    boundaries = {edge for k in by_slot for edge in (k, k + 1)}
    starts: dict[int, list[str]] = defaultdict(list)
    stops: dict[int, list[str]] = defaultdict(list)
    if not isinstance(events, list) or len(events) > 256:
        raise CaseError("Provide up to 256 documented exclusion intervals.")
    for event in events:
        fields(event, {"first", "last", "reason", "source"})
        first = integer(event["first"], "first cadence", low, high)
        last = integer(event["last"], "last cadence", first, high)
        reason = "event: " + text(event["reason"], "event reason")
        text(event["source"], "event source", 1024)
        starts[first].append(reason)
        stops[last + 1].append(reason)
        boundaries.update((first, last + 1))

    # Sweep endpoints rather than materializing every missing cadence.
    edges = sorted(boundaries)
    active: Counter[str] = Counter()
    counts: Counter[str] = Counter()
    timeline: list[Document] = []
    lost = 0
    for first, end in itertools.pairwise(edges):
        active.subtract(stops[first])
        active.update(starts[first])
        group = by_slot.get(first, [])
        remaining = [r for r in group if r["row"] not in drop]
        reasons = set(+active)
        if not group:
            reasons.add("absent cadence")
        elif not remaining:
            reasons.add("user exclusion")
        elif len(remaining) > 1:
            reasons.add("duplicate cadence")
        for r in remaining or group:
            reasons.update(_causes(r, tess))
        for r in group:
            r["excluded"] = r["row"] in drop or bool(active.total())
            r["causes"] = sorted(
                reasons
                if r["row"] not in drop
                else _causes(r, tess) | set(+active) | {"user exclusion"}
            )
        if not reasons:
            continue
        lost += end - first
        for reason in reasons:
            counts[reason] += end - first
        labels = sorted(reasons)
        if timeline and timeline[-1]["last"] == first - 1 and timeline[-1]["reasons"] == labels:
            timeline[-1]["last"] = end - 1
        else:
            timeline.append({"first": first, "last": end - 1, "reasons": labels})

    selected = [row for row in rows if not row["excluded"]]
    if reorder:
        if has_cadence:
            selected.sort(key=lambda r: r["cadence"])
        else:
            selected.sort(
                key=lambda r: (
                    r["native_time"] is None,
                    Decimal(r["time"] or r["native_time"] or "0"),
                )
            )
    slots = high - low + 1
    return {
        "original": _order(rows, seconds, has_cadence),
        "selected": _order(selected, seconds, has_cadence),
        "sort": reorder,
        "excluded_rows": {str(k): v for k, v in drop.items()},
        "events": events,
        "first": low,
        "last": high,
        "slots": slots,
        "usable": slots - lost,
        "lost": lost,
        "nominal_lost_s": lost * seconds,
        "duty": (slots - lost) / slots,
        "reasons": dict(counts),
        "timeline": timeline,
    }, selected
