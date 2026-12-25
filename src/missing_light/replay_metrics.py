"""Reveal outcomes without changing the fitted methods, support rule or case order."""

import math
from itertools import groupby

import numpy as np

from .evidence import Document
from .replay_inputs import SOURCES

Rows = list[Document]
Truth = dict[str, bool]


def risk(errors: int, known: int) -> Document:
    if not known:
        return dict(risk=None, interval=None)
    p = errors / known
    z = 1.95996398454
    center = p + z * z / (2 * known)
    half = z * math.sqrt((p * (1 - p) + z * z / (4 * known)) / known)
    width = 1 + z * z / known
    return dict(risk=p, interval=[max(0, (center - half) / width), min(1, (center + half) / width)])


def counts(n: int, accepted: int, known: int, errors: int) -> Document:
    bounds = [errors / accepted, (errors + accepted - known) / accepted] if accepted else None
    return dict(
        accepted=accepted,
        coverage=accepted / n,
        known=known,
        errors=errors,
        bounds=bounds,
        **risk(errors, known),
    )


def curve(rows: Rows, truth: Truth, order: str) -> Rows:
    def key(r: Document) -> float:
        if order == "support":
            return float(r["support"]["distance"])
        return 1 - abs(2 * float(r["scores"]["tree"]) - 1)

    selected = sorted((r for r in rows if r["scores"]), key=key)
    accepted = known = errors = 0
    points = [dict(limit=None, **counts(len(rows), 0, 0, 0))]
    for limit, block in groupby(selected, key):
        for row in block:
            accepted += 1
            if row["id"] in truth:
                known += 1
                errors += (row["scores"]["tree"] >= 0.5) != truth[row["id"]]
        points.append(dict(limit=limit, **counts(len(rows), accepted, known, errors)))
    return points


def confusion(pred: list[bool], y: list[bool]) -> Document:
    cells = dict.fromkeys(("tp", "fp", "tn", "fn"), 0)
    for guess, label in zip(pred, y, strict=True):
        cells[("t" if guess == label else "f") + ("p" if guess else "n")] += 1
    return cells


def change(base: list[bool], other: list[bool], y: list[bool], seed: int) -> Document:
    net = [int(b == t) - int(a == t) for a, b, t in zip(base, other, y, strict=True)]
    fixes, harms = net.count(1), net.count(-1)
    discordant = fixes + harms
    n = len(net)
    p = 2 * sum(math.comb(discordant, i) for i in range(min(fixes, harms) + 1)) / 2**discordant
    interval = None
    if n >= 2 and len(set(net)) > 1:
        # Resample the full paired outcome of a system, including unchanged calls.
        draws = np.random.default_rng(seed).multinomial(
            n, [fixes / n, harms / n, 1 - discordant / n], 4000
        )
        interval = np.quantile((draws[:, 0] - draws[:, 1]) / n, [0.025, 0.975]).tolist()
    return dict(
        fixes=fixes,
        harms=harms,
        ties=n - discordant,
        gain=(fixes - harms) / n,
        interval=interval,
        exact_p=min(1.0, p),
        confusion=confusion(other, y),
    )


def paired(rows: Rows, truth: Truth, kind: str, seed: int) -> Document:
    eligible = (
        [r for r in rows if kind in r["matched"]] if kind else [r for r in rows if r["scores"]]
    )
    cases = [r for r in eligible if r["id"] in truth]
    summary: Document = dict(eligible=len(eligible), n=len(cases), ids=[r["id"] for r in cases])
    if not cases:
        return summary

    def predictions(method: str) -> list[bool]:
        return [(r["matched"][kind] if kind else r["scores"])[method] >= 0.5 for r in cases]

    y = [truth[r["id"]] for r in cases]
    base = predictions("tree")
    neural = predictions("neural")
    summary.update(tree=confusion(base, y), neural=change(base, neural, y, seed))
    if kind:
        extra = predictions(kind)
        new = sum(len(r["added"][kind]["new"]) for r in cases)
        shared = sum(bool(r["added"][kind]["shared"]) for r in cases)
        added = change(base, extra, y, seed)
        gain = (added["fixes"] - added["harms"]) / new if new else None
        summary.update(
            added=added,
            vs_neural=change(neural, extra, y, seed),
            shared=shared,
            new_roots=new,
            per_root=gain,
        )
    return summary


def audit(rows: Rows, truth: Truth, seed: int, independent: bool) -> Document:
    answers = [r for r in rows if r["decision"] is not None]
    known = [r for r in answers if r["id"] in truth]
    errors = sum(r["decision"] != truth[r["id"]] for r in known)
    actions = {}
    for name, decision in (("positive", True), ("negative", False), ("abstain", None)):
        ids = [r["id"] for r in rows if r["decision"] is decision]
        actions[name] = dict(total=len(ids), known=sum(i in truth for i in ids))
    return dict(
        n=len(rows),
        adjudicated=sum(r["id"] in truth for r in rows),
        policy=counts(len(rows), len(answers), len(known), errors),
        actions=actions,
        curves={k: curve(rows, truth, k) for k in ("support", "confidence")},
        model=paired(rows, truth, "", seed),
        sources={k: paired(rows, truth, k, seed) for k in SOURCES} if independent else {},
    )


def analyze(record: Document, answers: Document, basis: str) -> Document:
    rows = record["cases"]
    truth = {
        i: r["label"] == "positive"
        for i, r in answers["by_id"].items()
        if r["basis"] == basis and r["label"] != "ambiguous"
    }
    seed = record["seed"]
    pooled = audit(rows, truth, seed, basis == "independent")
    groups = []
    for axis in rows[0]["domain"]:
        for level in sorted({r["domain"][axis] for r in rows}):
            subset = [r for r in rows if r["domain"][axis] == level]
            local = audit(subset, truth, seed, basis == "independent")
            alerts = []
            for method in ("neural", *pooled["sources"]):

                def gain(data: Document, name: str = method) -> float:
                    if name == "neural":
                        return float(data["model"].get("neural", {}).get("gain", 0))
                    return float(data["sources"][name].get("added", {}).get("gain", 0))

                if gain(pooled) > 0 and gain(local) < 0:
                    alerts.append(method)
            groups.append(dict(axis=axis, level=level, alerts=alerts, **local))
    return dict(pooled=pooled, groups=groups)


def reveal(record: Document, answers: Document) -> Document:
    return dict(
        answers=answers,
        analysis={basis: analyze(record, answers, basis) for basis in ("independent", "proxy")},
    )
