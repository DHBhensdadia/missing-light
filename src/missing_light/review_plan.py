"""Freeze a survey, reserve a probability sample, then allocate paired review time."""

import math
import random
from collections import Counter
from datetime import date
from pathlib import Path
from secrets import token_hex

from .evidence import CaseError, Document, decode, fields, integer, read_input
from .job_plan import fingerprint
from .pixel_inputs import bounded
from .reference import day, identifier, rows
from .survey_signals import fit, release, screen

AUDIENCES = ("private", "team", "public")
PLAN = {
    "reviewers",
    "adjudicator",
    "as_of",
    "minutes",
    "limit",
    "random",
    "seed",
    "products",
    "minimum_value",
    "min_ambiguity",
    "due_by",
    "items",
}
PROFILE = ("loss_ppm", "noise_ppm", "hours", "cadence", "period_days")


def scope(value: object) -> str:
    if not isinstance(value, str) or value not in AUDIENCES:
        raise CaseError("Choose private, team or public permission.")
    return value


def policy(path: Path, study: Document) -> Document:
    plan = fields(decode(read_input(path)), PLAN)
    names = rows(plan["reviewers"], "reviewers")
    if len(names) != 2 or len({identifier(x).lower() for x in [*names, plan["adjudicator"]]}) != 3:
        raise CaseError("Use two distinct reviewers and a separate adjudicator.")
    if day(plan["as_of"]) < study["date"]:
        raise CaseError("Plan predates the release.")
    if plan["due_by"] is not None:
        day(plan["due_by"])
    integer(plan["seed"], "seed", 0, 2**32 - 1)
    limit = integer(plan["limit"], "case limit", 1, 500)
    integer(plan["random"], "random sample", 1, limit)
    integer(plan["minutes"], "total reviewer minutes", 2, 10**6)
    integer(plan["minimum_value"], "minimum science value", 0, 5)
    bounded(plan["min_ambiguity"], "ambiguity filter", 0, 1)
    for value in rows(plan["products"], "product filters"):
        if not isinstance(value, str) or value not in {r["product"] for r in study["records"]}:
            raise CaseError("Unknown product filter.")
    items = plan["items"]
    if not isinstance(items, dict) or set(items) != {r["id"] for r in study["records"]}:
        raise CaseError("Provide exactly one input permission and cost per system.")
    for v in items.values():
        fields(v, {"minutes", "deadline", "value", "access"})
        integer(v["minutes"], "minutes per reviewer", 1, 1440)
        integer(v["value"], "science value", 0, 5)
        scope(v["access"])
        if v["deadline"] is not None:
            day(v["deadline"])
    return plan


def regime(r: Document) -> str:
    f = r["flux"]
    return ("faint" if f["magnitude"] >= 12 else "bright") + (
        " crowded" if f["contamination"] >= 0.2 else " isolated"
    )


def eligible(r: Document, plan: Document) -> str | None:
    if r["control"]:
        return "reserved control"
    if plan["items"][r["id"]]["access"] == "private":
        return "restricted input"
    if screen(r["flux"]) is None:
        return "insufficient coverage"
    return None


def features(r: Document, study: Document, plan: Document) -> Document:
    baseline = fit(r["flux"], study["method"])
    score = baseline["score"]
    p = r["probability"]
    high = score >= study["threshold"]
    # An external forecast is an optional second opinion, never a reference label.
    conflict = p is not None and (p >= 0.5) != high
    ambiguity = math.exp(-abs(score - study["threshold"]) / study["threshold"])
    if p is not None:
        ambiguity = max(ambiguity, 1 - abs(2 * p - 1))
    due = plan["items"][r["id"]]["deadline"]
    days = (date.fromisoformat(due) - date.fromisoformat(plan["as_of"])).days if due else None
    return dict(
        fit=baseline,
        high=high,
        conflict=conflict,
        ambiguity=ambiguity,
        urgency=0 if days is None else 1 / (1 + max(0, days) / 7),
    )


def filtered(r: Document, plan: Document) -> str | None:
    item = r["request"]
    if plan["products"] and r["product"] not in plan["products"]:
        return "product filter"
    if plan["due_by"] and (not item["deadline"] or item["deadline"] > plan["due_by"]):
        return "deadline filter"
    if item["value"] < plan["minimum_value"]:
        return "value filter"
    if r["signals"]["ambiguity"] < plan["min_ambiguity"]:
        return "ambiguity filter"
    return None


def allocate(study: Document, plan: Document) -> Document:
    pool = []
    for r in study["records"]:
        r.update(
            request=plan["items"][r["id"]],
            regime=regime(r),
            arm=None,
            excluded=eligible(r, plan),
            rank=None,
        )
        if r["excluded"] is None:
            pool.append(r)
    n = len(pool)
    size = plan["random"]
    if size > n:
        raise CaseError("Too few eligible systems for the independent sample.")
    worst = sum(sorted((2 * r["request"]["minutes"] for r in pool), reverse=True)[:size])
    if worst > plan["minutes"]:
        raise CaseError(
            "Budget must fit every possible random draw. Reduce the sample or add time."
        )
    chosen = random.Random(plan["seed"]).sample(pool, size)
    for r in chosen:
        r["arm"] = "random"
    frequencies = Counter(r["regime"] for r in pool)
    for r in pool:
        s = features(r, study, plan)
        item = r["request"]
        scarcity = 1 - math.sqrt(frequencies[r["regime"]] / n)
        s["scarcity"] = scarcity
        utility = 2 * s["conflict"] + s["ambiguity"] + scarcity + s["urgency"] + item["value"] / 5
        s["priority"] = utility / (2 * item["minutes"])
        r["signals"] = s
        if not r["arm"]:
            r["excluded"] = filtered(r, plan)
    used = sum(2 * r["request"]["minutes"] for r in chosen)
    targets = sorted(
        (r for r in pool if not r["arm"] and not r["excluded"]),
        key=lambda r: (-r["signals"]["priority"], r["id"]),
    )
    for rank, r in enumerate(targets, 1):
        r["rank"] = rank
        cost = 2 * r["request"]["minutes"]
        if len(chosen) >= plan["limit"]:
            r["excluded"] = "case limit"
        elif used + cost > plan["minutes"]:
            r["excluded"] = "time limit"
        else:
            chosen.append(r)
            used += cost
            r["arm"] = "targeted"
    order = [r["id"] for r in chosen]
    return dict(eligible=n, order=order, minutes=used, random_fraction=size / n)


def prepare(source: Path, settings: Path) -> Document:
    study = release(source)
    plan = policy(settings, study)
    allocation = allocate(study, plan)
    packets: Document = {}
    for name in plan["reviewers"]:
        sequence = allocation["order"]
        packets[name] = dict(batch=token_hex(16), tickets={token_hex(16): rid for rid in sequence})
    return dict(version="review/1", study=study, plan=plan, allocation=allocation, packets=packets)


def packet(data: Document, name: str) -> Document:
    if name not in data["packets"]:
        raise CaseError("Unknown reviewer.")
    mapping = data["packets"][name]
    records = {r["id"]: r for r in data["study"]["records"]}
    cards = []
    # Random ticket order hides allocation rank and survives a database round trip.
    for ticket, rid in sorted(mapping["tickets"].items()):
        flux = records[rid]["flux"]
        cards.append(dict(ticket=ticket, **{k: flux[k] for k in PROFILE}))
    return dict(
        mode="blind", reviewer=name, batch=mapping["batch"], cards=cards, check=fingerprint(cards)
    )
