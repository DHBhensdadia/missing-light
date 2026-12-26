"""Describe invitations, response bias and original agreement without rewriting decisions."""

from collections import Counter

from .evidence import Document
from .review_plan import PROFILE
from .review_store import LABELS, Ledger


def agreement(pairs: list[tuple[str, str]]) -> Document:
    matrix = [[pairs.count((a, b)) for b in LABELS] for a in LABELS]
    n = len(pairs)
    same = sum(a == b for a, b in pairs)
    left = Counter(a for a, b in pairs)
    right = Counter(b for a, b in pairs)
    expected = sum(left[k] * right[k] for k in LABELS)
    return dict(
        n=n,
        counts=matrix,
        labels=list(LABELS),
        same=same,
        observed=same / n if n else None,
        chance=expected / n**2 if n else None,
        kappa=(same * n - expected) / (n * n - expected) if n * n > expected else None,
    )


def stats(group: list[Document], frame: list[Document]) -> Document:
    complete = [r for r in group if r["returned"] == 2]
    votes = [tuple(e["body"]["verdict"] for e in r["pair"]) for r in complete]
    pairs = [(a, b) for a, b in votes]
    flags = [r for r in complete if r["signals"]["conflict"]]
    candidates = sum(a == b == "candidate" for a, b in pairs)
    unknown = len(group) - len(complete)
    minutes = sum(2 * r["request"]["minutes"] for r in group)
    regimes = {}
    for key in sorted({r["regime"] for r in frame}):
        total = sum(r["regime"] == key for r in frame)
        invited = sum(r["regime"] == key for r in group)
        responded = sum(r["regime"] == key for r in complete)
        regimes[key] = dict(
            eligible=total,
            invited=invited,
            paired=responded,
            eligible_share=total / len(frame),
            invited_share=invited / len(group) if group else None,
            paired_share=responded / len(complete) if complete else None,
            response=responded / invited if invited else None,
        )
    return dict(
        invited=len(group),
        paired=len(complete),
        minutes=minutes,
        one=sum(r["returned"] == 1 for r in group),
        neither=sum(r["returned"] == 0 for r in group),
        response=len(complete) / len(group) if group else None,
        paired_candidates=candidates,
        uncertain=sum("uncertain" in p for p in pairs),
        model_conflicts=len(flags),
        disagreements_per_hour=60 * sum(a != b for a, b in pairs) / minutes if minutes else None,
        candidate_bounds=[candidates / len(group), (candidates + unknown) / len(group)]
        if group
        else None,
        agreement=agreement(pairs),
        regimes=regimes,
    )


def report(ledger: Ledger) -> Document:
    data = ledger.data
    rows = []
    allocation = data["allocation"]
    order = allocation["order"]
    for rid in [*order, *(k for k, r in ledger.records.items() if not r["arm"])]:
        r = ledger.records[rid]
        pair = ledger.pair(rid)
        row = dict(
            id=rid,
            arm=r["arm"],
            excluded=r["excluded"],
            rank=r["rank"],
            regime=r["regime"],
            product=r["product"],
            request=r["request"],
            returned=len(pair),
        )
        if len(pair) == 2:
            row.update(
                pair=pair,
                disputed=pair[0]["body"]["verdict"] != pair[1]["body"]["verdict"],
                target=r["target"],
                catalogue=r["catalogue"],
                profile={k: r["flux"][k] for k in PROFILE},
                signals=r["signals"],
                truth=r["truth"],
                probability=r["probability"],
                earlier=r["review"],
                history=[e for e in ledger.events[rid] if e["kind"] != "answer"],
            )
        rows.append(row)
    frame = [
        r
        for r in rows
        if r["excluded"] not in ("restricted input", "reserved control", "insufficient coverage")
    ]
    arms = {k: stats([r for r in rows if r["arm"] == k], frame) for k in ("random", "targeted")}
    all_pairs = [
        (r["pair"][0]["body"]["verdict"], r["pair"][1]["body"]["verdict"])
        for r in rows
        if r["returned"] == 2
    ]
    return dict(
        mode="coordinator",
        campaign=ledger.check,
        source={
            k: data["study"][k] for k in ("name", "kind", "date", "sha256", "threshold", "method")
        },
        plan={k: v for k, v in ledger.plan.items() if k != "items"},
        allocation=allocation,
        rows=rows,
        arms=arms,
        agreement=agreement(all_pairs),
        excluded=dict(Counter(r["excluded"] for r in rows if r["excluded"])),
    )
