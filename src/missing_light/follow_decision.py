"""Compare follow-up actions by expected information and asymmetric decision loss."""

from decimal import Decimal
from math import log2
from statistics import mean, stdev

from .evidence import CaseError, Document, fields, text
from .follow_photometry import detector, schedule, window
from .night_clock import bounded, items

type Prob = list[float]
type Channel = dict[str, Prob]
MODES = ("Reference", "Equal priors", "Poor weather", "Low sensitivity")
LOST = "Unusable"


def normalized(values: Prob) -> Prob:
    total = sum(values)
    if total <= 0:
        raise CaseError("The observation has zero likelihood in this model.")
    return [v / total for v in values]


def entropy(weights: Prob) -> float:
    return -sum(p * log2(p) for p in weights if p > 0)


def risk(plan: Document, weights: Prob) -> Document:
    keep = sum(p for p, s in zip(weights, plan["scenarios"], strict=True) if s["retain"])
    costs = plan["cost"]
    risks = {
        "defer": costs["defer"],
        "retain": (1 - keep) * costs["false_keep"],
        "dismiss": keep * costs["false_dismiss"],
    }
    action = min(risks, key=lambda key: risks[key])
    return dict(action=action, loss=risks[action], retain_mass=keep)


def prior(plan: Document, mode: str) -> Prob:
    return normalized([1.0 if mode == "Equal priors" else s["weight"] for s in plan["scenarios"]])


def prepare(plan: Document) -> list[Document]:
    fields(plan, {"format", "target", "kind", "clock", "scenarios", "cost", "tests"})
    names = plan["names"] = labels(plan)
    if len(names) < 2:
        raise CaseError("Compare at least two hypotheses.")
    costs = fields(plan["cost"], {"false_dismiss", "false_keep", "defer", "per_hour", "budget_h"})
    for k, v in costs.items():
        bounded(v, k, 1e-6, 100000)
    actions = []
    keys = set()
    windows: dict[str, tuple[Decimal, Decimal]] = {}
    for raw in items(plan["tests"], "tests", 1, 24):
        common = {"id", "group", "method", "hours", "clear"}
        phot = isinstance(raw, dict) and "window" in raw
        a = fields(
            raw, common | ({"window", "cadence_s", "slots_min"} if phot else {"likelihoods"})
        )
        key = text(a["id"], "test name", 80)
        if key in keys:
            raise CaseError("Duplicate action ID.")
        keys.add(key)
        text(a["group"], "independent group", 80)
        text(a["method"], "method", 80)
        hours = bounded(a["hours"], "charged hours", 0.001, 10000)
        clear = bounded(a["clear"], "clear chance", 0, 1)
        test = None
        channels: dict[str, Channel] = {}
        if phot:
            w = window(a["window"], names)
            grid = schedule(w, a["cadence_s"], a["slots_min"])
            if sum(b - a0 for a0, b in a["slots_min"]) > hours * 60 + 0.01:
                raise CaseError("Include the observing time in the charged hours.")
            if a["slots_min"]:
                centre = Decimal(w["bjd_tdb"]) * 1440
                start = centre + Decimal(str(a["slots_min"][0][0]))
                end = centre + Decimal(str(a["slots_min"][-1][1]))
                if windows and start < windows[next(reversed(windows))][0]:
                    raise CaseError("List dated visits in order of starting time.")
                windows[key] = start, end
            test = detector(w, grid)
            test["times"] = grid.tolist()
            if not test["usable"]:
                clear = 0.0
        else:
            matrix = a["likelihoods"]
            if not isinstance(matrix, dict) or not 2 <= len(matrix) <= 12 or LOST in matrix:
                raise CaseError("Provide distinct usable outcomes.")
            for outcome, values in matrix.items():
                text(outcome, "outcome", 80)
                for x in fields(values, set(names)).values():
                    bounded(x, "probability", 0, 1)
            if any(abs(sum(v[name] for v in matrix.values()) - 1) > 1e-10 for name in names):
                raise CaseError("Outcome probabilities must sum to one per hypothesis.")
        for mode in MODES:
            usable = clear * (0.35 if mode == "Poor weather" else 1)
            if phot:
                detect = (
                    [v["faint" if mode == "Low sensitivity" else "power"] for v in test["limits"]]
                    if test
                    else []
                )
                if not detect:
                    detect = [0.0] * len(names)
                channel = {"Dip": detect, "Quiet": [1 - p for p in detect]}
            else:
                channel = {
                    outcome: [values[name] for name in names]
                    for outcome, values in sorted(a["likelihoods"].items())
                }
                if mode == "Low sensitivity":
                    channel = {
                        o: [0.5 * (v + mean(row)) for v in row] for o, row in channel.items()
                    }
            channels[mode] = {o: [p * usable for p in row] for o, row in channel.items()}
            channels[mode][LOST] = [1 - usable] * len(names)
        actions.append(
            dict(
                id=key,
                method=a["method"],
                group=a["group"],
                hours=hours,
                clear=clear,
                test=test,
                channels=channels,
            )
        )
    # After a dated visit, we cannot go back and acquire a missed or overlapping one.
    for action in actions:
        visit = windows.get(action["id"])
        action["closes"] = [
            other["id"]
            for other in actions
            if action["group"] == other["group"]
            or (visit and other["id"] in windows and windows[other["id"]][0] < visit[1])
        ]
    return actions


def labels(plan: Document) -> list[str]:
    names = []
    for raw in items(plan["scenarios"], "scenarios", 1, 10):
        s = fields(raw, {"name", "weight", "retain"})
        name = text(s["name"], "scenario", 80)
        if name in names or type(s["retain"]) is not bool:
            raise CaseError("Use unique hypotheses with boolean retention labels.")
        names.append(name)
        bounded(s["weight"], "prior weight", 1e-10, 1e10)
    return names


def update(weights: Prob, likelihood: Prob) -> tuple[float, Prob]:
    joint = [p * value for p, value in zip(weights, likelihood, strict=True)]
    mass = sum(joint)
    return mass, normalized(joint) if mass else weights


def evaluate(plan: Document, a: Document, p: Prob, mode: str) -> Document:
    original = risk(plan, p)
    h = entropy(p)
    bits = gain = switch = 0.0
    branches = []
    for result, row in a["channels"][mode].items():
        mass, post = update(p, row)
        choice = risk(plan, post)
        bits += mass * (h - entropy(post))
        gain += mass * (original["loss"] - choice["loss"])
        if original["action"] != choice["action"]:
            switch += mass
        branches.append(dict(outcome=result, chance=mass, weights=post, decision=choice))
    hours = a["hours"]
    useful = hours * (1 - a["channels"][mode][LOST][0])
    return dict(
        id=a["id"],
        bits=max(0.0, bits),
        per_hour=max(0.0, bits) / hours,
        per_usable=max(0.0, bits) / useful if useful > 0 else None,
        net=gain - plan["cost"]["per_hour"] * hours,
        switch=switch,
        branches=branches,
    )


def choices(plan: Document, actions: list[Document], p: Prob, mode: str) -> Document:
    scores = [evaluate(plan, a, p, mode) for a in actions]
    baseline = next((v for v in scores if v["per_usable"] is not None), None)
    best = max((v for v in scores if v["net"] > 1e-10), key=lambda v: v["net"], default=None)
    return dict(
        mode=mode,
        weights=p,
        entropy=entropy(p),
        decision=risk(plan, p),
        earliest=baseline["id"] if baseline else None,
        next_test=best["id"] if best else None,
        ranked=sorted(scores, key=lambda v: -v["per_hour"]),
    )


def remaining(
    plan: Document, actions: list[Document], closed: set[str], spent: float
) -> list[Document]:
    return [
        a
        for a in actions
        if a["id"] not in closed and a["hours"] + spent <= plan["cost"]["budget_h"] + 1e-9
    ]


def policy(
    plan: Document, actions: list[Document], truth: str, outcomes: Document, style: str
) -> Document:
    p = prior(plan, "Reference")
    spent = 0.0
    used: set[str] = set()
    trace = []
    while available := remaining(plan, actions, used, spent):
        if style == "Adaptive":
            scores = [evaluate(plan, a, p, "Reference") for a in available]
            i = max(range(len(scores)), key=lambda j: scores[j]["net"])
            if scores[i]["net"] <= 1e-10:
                break
            action = available[i]
        else:
            action = available[0]
            if style == "Fixed" and risk(plan, p)["action"] != "defer":
                break
        key = action["id"]
        value = outcomes[key]
        mass, p = update(p, action["channels"]["Reference"][value])
        if mass == 0:
            raise CaseError("Replay outcome impossible under the available hypotheses.")
        spent += action["hours"]
        used.update(action["closes"])
        trace.append(dict(id=key, result=value, weights=p))
    decision = risk(plan, p)["action"]
    actual = plan["scenarios"][plan["names"].index(truth)]["retain"]
    dismiss = decision == "dismiss" and actual
    keep = decision == "retain" and not actual
    cost = plan["cost"]
    loss = (
        cost["false_dismiss"]
        if dismiss
        else cost["false_keep"]
        if keep
        else cost["defer"]
        if decision == "defer"
        else 0
    )
    return dict(
        trace=trace,
        hours=spent,
        decision=decision,
        false_dismiss=dismiss,
        false_keep=keep,
        loss=loss + spent * cost["per_hour"],
    )


def replay(plan: Document, actions: list[Document], cases: object) -> Document:
    ids = set()
    results = []
    keys = {a["id"] for a in actions}
    policies = ["Adaptive", "Fixed", "Full budget"]
    for raw in items(cases, "paired replay cases", 2, 2000):
        c = fields(raw, {"system", "truth", "outcomes"})
        key = text(c["system"], "system key", 96)
        if key in ids or c["truth"] not in plan["names"]:
            raise CaseError("Use one held-out case per system and a known truth label.")
        ids.add(key)
        outcomes = fields(c["outcomes"], keys)
        if any(
            text(outcomes[a["id"]], "outcome") not in a["channels"]["Reference"] for a in actions
        ):
            raise CaseError("Unknown replay outcome.")
        results.append(
            dict(
                system=key,
                outcomes=outcomes,
                truth=c["truth"],
                runs={
                    style: policy(plan, actions, c["truth"], outcomes, style) for style in policies
                },
            )
        )
    totals = []
    for style in policies:
        tested = [v["runs"][style] for v in results]
        delta = [
            r["loss"] - v["runs"]["Adaptive"]["loss"] for r, v in zip(tested, results, strict=True)
        ]
        totals.append(
            dict(
                policy=style,
                mean_hours=mean(r["hours"] for r in tested),
                false_dismiss=sum(r["false_dismiss"] for r in tested),
                false_keep=sum(r["false_keep"] for r in tested),
                deferred=sum(r["decision"] == "defer" for r in tested),
                mean_loss=mean(r["loss"] for r in tested),
                paired_difference=mean(delta),
                paired_se=stdev(delta) / len(delta) ** 0.5,
            )
        )
    return dict(cases=results, totals=totals)
