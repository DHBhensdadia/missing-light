"""Reconstruct the frozen experiment before accepting any new evidence."""

from pathlib import Path

import numpy as np

from .evidence import CaseError, Document, decode, digest, encode, fields, read_input, text
from .follow_decision import LOST, MODES, choices, prepare, prior, remaining, update
from .follow_photometry import CUT, DETECTION, detector, extract, window
from .night_clock import bounded


def receipt(value: Document) -> str:
    return digest((encode(value) + "\n").encode())


def entry(plan: Document, key: str) -> Document:
    tests: list[Document] = plan["tests"]
    for raw in tests:
        if raw["id"] == key:
            return raw
    raise CaseError("Unknown diagnostic.")


def observation(path: Path, plan: Document, parent: str) -> Document:
    raw = read_input(path)
    obj = fields(decode(raw), {"forecast", "test", "outcome", "note", "measurement"})
    if obj["forecast"] != parent:
        raise CaseError("The return belongs to a different forecast.")
    text(obj["note"], "conditions or reason", 512)
    key = text(obj["test"], "diagnostic", 80)
    test = entry(plan, key)
    m = obj["measurement"]
    data = None
    if "window" in test and obj["outcome"] != LOST:
        if obj["outcome"] != "Measure":
            raise CaseError("Return the measured table or mark the visit unusable.")
        fields(m, {"selection", "band", "exposure_s", "red_ppm", "white_ppm", "decay_min"})
        if m["band"] != test["window"]["band"]:
            raise CaseError("Return the forecast passband.")
        w = test["window"]
        data = extract(
            path,
            m["selection"],
            dict(w, exposure_s=bounded(m["exposure_s"], "integration", 0.1, 3600)),
            plan["kind"],
        )
    elif m is not None:
        raise CaseError("Unexpected photometry for this outcome.")
    return dict(
        return_sha256=digest(raw),
        forecast=parent,
        test=key,
        outcome=text(obj["outcome"], "outcome", 80),
        note=obj["note"],
        data=data,
        noise={k: v for k, v in m.items() if k not in ("selection", "band")} if m else None,
    )


def evidence(event: Document, plan: Document, action: Document) -> Document:
    result = event["outcome"]
    likelihood = None
    measured = None
    if result == LOST:
        status = "Inconclusive"
    elif action["test"] is None:
        likelihood = action["channels"]["Reference"].get(result)
        if likelihood is None:
            raise CaseError("Return one of the planned outcome labels.")
        status = "Reported outcome"
    else:
        spec = window(entry(plan, action["id"])["window"], plan["names"])
        noise = event["noise"]
        for k, low, h in [
            ("white_ppm", 0.01, 1e6),
            ("red_ppm", 0, 1e6),
            ("decay_min", 0.01, 10000),
        ]:
            bounded(noise[k], k, low, h)
        data = event["data"]
        measured = detector(dict(spec, **noise), np.array(data["times"]), np.array(data["ppm"]))
        status = "Inconclusive"
        if measured["usable"]:
            dip = measured["z"] >= CUT
            result = "Dip" if dip else "Quiet"
            power = [v["power"] for v in measured["limits"]]
            likelihood = power if dip else [1 - x for x in power]
            if dip:
                status = "Detected"
            elif max(power) >= DETECTION and min(power) < DETECTION:
                status = "Informative absence"
            elif min(power) >= DETECTION:
                status = "Shared mismatch"
            else:
                status = "Weak absence"
    return dict(
        id=action["id"],
        note=event["note"],
        result=result,
        status=status,
        likelihood=likelihood,
        measured=measured,
        data=event["data"],
        noise=event["noise"],
        forecast=event["forecast"],
        return_sha256=event["return_sha256"],
    )


def campaign(book: Document) -> Document:
    plan = book["plan"].copy()
    actions = prepare(plan)
    states = {m: prior(plan, m) for m in MODES}
    initial = choices(plan, remaining(plan, actions, set(), 0), states["Reference"], "Reference")
    closed: set[str] = set()
    spent = 0.0
    seen: set[str] = set()
    history = []
    for i, event in enumerate(book["events"]):
        parent = dict(book, events=book["events"][:i])
        if event["forecast"] != receipt(parent):
            raise CaseError("Broken forecast history.")
        candidates = {a["id"]: a for a in remaining(plan, actions, closed, spent)}
        if event["test"] not in candidates:
            raise CaseError("Repeated, linked, expired or over-budget diagnostic.")
        action = candidates[event["test"]]
        if action["clear"] == 0 and event["outcome"] != LOST:
            raise CaseError("No usable observation was planned.")
        if event["data"]:
            keys = {event["data"]["table_sha256"], event["data"]["upstream"]} - {None}
            if seen.intersection(keys):
                raise CaseError("Do not reuse the same underlying exposures.")
            seen.update(keys)
        record = evidence(event, plan, action)
        record["before"] = states["Reference"]
        like = record["likelihood"]
        if like is not None:
            for mode, p in states.items():
                # Once measured, the actual observing conditions replace the planning stress.
                mass, post = update(p, like)
                if not mass:
                    raise CaseError("Observation impossible in all scenarios. Revisit the model.")
                states[mode] = post
        record["after"] = states["Reference"]
        record["disfavoured"] = [
            name
            for name, a, b in zip(plan["names"], record["before"], record["after"], strict=True)
            if b < a - 1e-10
        ]
        history.append(record)
        closed.update(action["closes"])
        spent += action["hours"]
    available = remaining(plan, actions, closed, spent)
    modes = [choices(plan, available, states[m], m) for m in MODES]
    return dict(actions=actions, initial=initial, history=history, modes=modes, spent=spent)
