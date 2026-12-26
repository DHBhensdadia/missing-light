"""Recompute after one release dependency changes. Keep labels out of every score."""

import math
from collections import Counter

import numpy as np

from .evidence import CaseError, Document
from .survey_signals import fit

INPUTS = ("flux", "product", "sector", "detector", "tick")


def decision(r: Document, d: Document) -> bool | None:
    return None if r["fit"] is None else bool(r["fit"]["score"] >= d["threshold"])


def claim(r: Document, d: Document) -> Document:
    result = r["fit"]
    cat = r["catalogue"]
    ratio = radius = None
    if result and cat["fraction"] and 0 < result["depth_ppm"] < 1e6 * cat["fraction"]:
        ratio = math.sqrt(result["depth_ppm"] / 1e6 / cat["fraction"])
        if cat["radius_solar"]:
            radius = ratio * cat["radius_solar"]
    found = decision(r, d)
    truth = r["truth"]
    return dict(
        signal=found,
        period_days=r["flux"]["period_days"],
        hours=result["hours"] if result else None,
        score=result["score"] if result else None,
        depth_ppm=result["depth_ppm"] if result else None,
        host=cat["host"],
        radius_solar=radius,
        radius_ratio=ratio,
        review=r["review"],
        truth=truth,
        error=None if found is None or truth is None else found != (truth == "positive"),
    )


def reading(a: Document, b: Document, old: Document, new: Document) -> Document:
    before, after = claim(a, old), claim(b, new)
    steps: Document = {}

    def add(name: str, r: Document, policy: Document) -> None:
        trial = claim(r, policy)
        steps[name] = dict(claim=trial, changed=[k for k in before if before[k] != trial[k]])

    if any(a[k] != b[k] for k in INPUTS):
        result = fit(b["flux"], old["method"]) if b["fast"] is not None else None
        add(
            "observation",
            dict(b, fit=result, catalogue=a["catalogue"], truth=a["truth"], review=a["review"]),
            old,
        )
    if a["catalogue"] != b["catalogue"]:
        add("catalogue", dict(a, catalogue=b["catalogue"]), old)
    if (old["method"], old["threshold"]) != (new["method"], new["threshold"]):
        result = fit(a["flux"], new["method"]) if a["fast"] is not None else None
        add("method", dict(a, fit=result), new)
    for name in ("review", "truth"):
        if a[name] != b[name]:
            add(name, dict(a, **{name: b[name]}), old)
    fields = [k for k in before if before[k] != after[k]]
    isolated = {k: [name for name, step in steps.items() if k in step["changed"]] for k in fields}
    # A joint change can matter even though neither individual update crosses the cut.
    if before["signal"] is None or after["signal"] is None:
        status = "unsupported"
    elif before["signal"] != after["signal"]:
        status = "gained" if after["signal"] else "lost"
    elif after["signal"] and any(
        k in fields for k in ("period_days", "hours", "depth_ppm", "host")
    ):
        status = "shifted"
    else:
        status = "stable"
    affected = bool(fields or "observation" in steps or "catalogue" in steps)
    return dict(
        id=b["id"],
        status=status,
        before=before,
        after=after,
        steps=steps,
        changed=fields,
        isolated=isolated,
        joint_only=[k for k, v in isolated.items() if not v],
        affected=affected,
        reopen=affected and a["review"] != "unreviewed",
        probability_changed=a["probability"] != b["probability"],
    )


def calibration(records: list[Document]) -> Document:
    usable = [r for r in records if r["probability"] is not None and r["truth"] is not None]
    bins = []
    brier = 0.0
    gap = 0.0
    for i in range(5):
        cells = [r for r in usable if min(int(r["probability"] * 5), 4) == i]
        if not cells:
            continue
        mean = sum(c["probability"] for c in cells) / len(cells)
        rate = sum(c["truth"] == "positive" for c in cells) / len(cells)
        gap += len(cells) * abs(mean - rate)
        brier += sum((c["probability"] - (c["truth"] == "positive")) ** 2 for c in cells)
        bins.append(dict(bin=i, n=len(cells), mean=mean, rate=rate))
    return dict(
        n=len(usable),
        bins=bins,
        brier=brier / len(usable) if usable else None,
        ece=gap / len(usable) if usable else None,
    )


def rates(records: list[Document], d: Document) -> Document:
    count = len(records)
    scores = [r["fit"]["score"] for r in records if r["fit"]]
    truth = [r for r in records if r["truth"] is not None]
    adjudicated = [r for r in truth if r["fit"]]
    errors = sum(decision(r, d) != (r["truth"] == "positive") for r in adjudicated)
    return dict(
        n=count,
        known=len(truth),
        positives=sum(r["truth"] == "positive" for r in truth),
        scored=len(scores),
        failed=count - len(scores),
        evaluated=len(adjudicated),
        errors=errors,
        error_rate=errors / len(adjudicated) if adjudicated else None,
        failure_rate=(count - len(scores)) / count if count else None,
        missing_clock=sum(r["tick"] is None for r in records),
        missing_probability=sum(r["probability"] is None for r in records),
        quartiles=np.percentile(scores, [25, 50, 75]).tolist() if scores else None,
        calibration=calibration(records),
    )


def drift(old: Document, new: Document, matched: list[tuple[Document, Document]]) -> Document:
    fixed = []
    excluded = []
    for a, b in matched:
        if not (a["control"] or b["control"]):
            continue
        if (
            a["control"]
            and b["control"]
            and a["truth"] is not None
            and all(a[k] == b[k] for k in (*INPUTS, "truth", "catalogue"))
        ):
            fixed.append((a, b))
        else:
            excluded.append(a["id"])
    correct = []
    for a, b in fixed:
        if a["fit"] and b["fit"]:
            positive = a["truth"] == "positive"
            correct.append((decision(a, old) == positive, decision(b, new) == positive))
    discordant = sum(x != y for x, y in correct)
    tail = min(correct.count((False, True)), correct.count((True, False)))
    p = 2 * sum(math.comb(discordant, i) for i in range(tail + 1)) / 2**discordant
    controls = dict(
        exact_p=min(1.0, p) if correct else None,
        ids=[a["id"] for a, b in fixed],
        excluded=excluded,
        before=rates([a for a, b in fixed], old),
        after=rates([b for a, b in fixed], new),
        paired=len(correct),
        fixes=correct.count((False, True)),
        harms=correct.count((True, False)),
    )
    shifts = {}
    for key in ("sector", "product", "detector", "brightness"):

        def value(r: Document, field: str = key) -> str:
            if field == "brightness":
                return "faint" if r["flux"]["magnitude"] >= 12 else "bright"
            return str(r[field])

        a_counts = Counter(value(r) for r in old["records"])
        b_counts = Counter(value(r) for r in new["records"])
        fractions = [
            abs(a_counts[k] / len(old["records"]) - b_counts[k] / len(new["records"]))
            for k in set(a_counts) | set(b_counts)
        ]
        shifts[key] = dict(
            before=dict(a_counts), after=dict(b_counts), total_variation=math.fsum(fractions) / 2
        )
    return dict(
        before=rates(old["records"], old),
        after=rates(new["records"], new),
        controls=controls,
        population=shifts,
    )


def compare(old: Document, new: Document) -> Document:
    if old["date"] >= new["date"] or old["name"] == new["name"] or old["kind"] != new["kind"]:
        raise CaseError("Choose distinct releases in date order with the same outcome basis.")
    left = {r["id"]: r for r in old["records"]}
    right = {r["id"]: r for r in new["records"]}
    targets = {r["target"].casefold(): k for k, r in left.items()}
    if any(targets.get(r["target"].casefold(), k) != k for k, r in right.items()):
        raise CaseError("A target changed its stable signal identifier.")
    matched = [(left[k], right[k]) for k in sorted(left.keys() & right.keys())]
    if any(a["target"] != b["target"] for a, b in matched):
        raise CaseError("A matched signal changed its target identity.")
    changes = [reading(a, b, old, new) for a, b in matched]
    return dict(
        baseline=old,
        added=sorted(right.keys() - left.keys()),
        removed=sorted(left.keys() - right.keys()),
        changes=changes,
        reopen=[c["id"] for c in changes if c["reopen"]],
        affected=[c["id"] for c in changes if c["affected"]],
        drift=drift(old, new, matched),
    )
