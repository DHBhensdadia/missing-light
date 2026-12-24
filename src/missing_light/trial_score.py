"""Score two frozen submissions with identical support and review capacity."""

import math
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
from random import Random
from statistics import fmean

from .evaluation import Alert, Sequence
from .evidence import CaseError, Document, decode, digest, fields, integer, number, read_input, text
from .job_plan import fingerprint
from .reference import identifier
from .trial_design import curve_at, manifest_at
from .trial_models import IMPOSTORS, NULLS


def _submission(path: Path, manifest: Document) -> Document:
    raw = read_input(path)
    body = fields(decode(raw), {"study", "method", "environment", "predictions"})
    identifier(body["method"])
    text(body["environment"], "method environment")
    if body["study"] != fingerprint(manifest):
        raise CaseError("Method used a different study or search configuration.")
    items = body["predictions"]
    if not isinstance(items, dict) or set(items) != set(manifest["curves"]):
        raise CaseError("Require one prediction per curve, including abstentions.")
    periods = set(manifest["search"]["periods"])
    for item in items.values():
        fields(item, {"score", "epoch", "period", "decision", "seconds", "peak_bytes"})
        integer(item["peak_bytes"], "peak bytes")
        if number(item["seconds"], "elapsed time") < 0 or item["seconds"] > 1e9:
            raise CaseError("Invalid runtime.")
        if item["decision"] not in ("planet", "other", "abstain"):
            raise CaseError("Use planet, other or abstain for classification.")
        if not 0 <= number(item["score"], "score") <= 1e100:
            raise CaseError("Invalid ranking score.")
        if item["period"] is None:
            if item["epoch"] is not None or item["score"] != 0 or item["decision"] != "abstain":
                raise CaseError("A missing clock requires zero score and abstention.")
        elif (
            number(item["period"], "period") not in periods
            or abs(number(item["epoch"], "epoch")) > 1e6
        ):
            raise CaseError("Prediction is outside the supplied clock grid.")
    body["sha256"] = digest(raw)
    return body


def select(items: Document, grid: Document) -> tuple[set[str], set[str]]:
    """Keep an entire tied score group together, even at the review boundary."""
    by_score: dict[float, set[str]] = defaultdict(set)
    for key, item in items.items():
        if item["score"] >= grid["threshold"]:
            by_score[item["score"]].add(key)
    chosen: set[str] = set()
    for score in sorted(by_score, reverse=True):
        if len(chosen) == grid["capacity"]:
            break
        if len(chosen) + len(by_score[score]) > grid["capacity"]:
            return chosen, by_score[score]
        chosen.update(by_score[score])
    return chosen, set()


def match(target: Document, entry: Document) -> str:
    cycles = target["support"]["cycles"]
    if len(cycles) < 2 or entry["period"] is None:
        return "none"
    orbit = target["orbit"]
    period = Fraction(str(orbit["period"]))
    first = Fraction(str(orbit["epoch"])) + cycles[0] * period
    tolerance = Fraction(str(target["support"]["duration"])) / 4
    expected = Sequence(first, period, cycles[-1] - cycles[0], tolerance)
    result = expected.match(
        Alert(
            "trial", "variant", Fraction(str(entry["epoch"])), Fraction(str(entry["period"])), False
        )
    )
    if result and result["kind"] == "double":
        # Require two actually sampled events of the matched parity.
        epoch = Fraction(str(entry["epoch"]))
        proposed = Fraction(str(entry["period"]))
        aligned = 0
        for cycle in cycles:
            diff = Fraction(str(orbit["epoch"])) + cycle * period - epoch
            if abs(diff - round(diff / proposed) * proposed) <= tolerance:
                aligned += 1
        if aligned < 2:
            return "none"
    return str(result["kind"]) if result else "none"


def _missed_centers(target: Document, item: Document, reviewed: bool) -> int:
    cycles = target["support"]["cycles"]
    if not reviewed:
        return len(cycles)
    orbit = target["orbit"]
    limit = target["support"]["duration"] / 4
    return sum(
        abs(math.remainder(orbit["epoch"] + k * orbit["period"] - item["epoch"], item["period"]))
        > limit
        for k in cycles
    )


def _summary(target: Document, method: Document, selected: set[str], threshold: float) -> Document:
    keys = target["arms"]
    items = {k: method["predictions"][key] for k, key in keys.items()}
    reviewed = {k: token in selected for k, token in keys.items()}

    def clock(name: str) -> str:
        if items[name]["score"] < threshold:
            return "none"
        return match(target, items[name])

    candidate = items["injected"]
    twin = items["twin"]
    inconsistent = any(candidate[k] != twin[k] for k in ("score", "period", "epoch", "decision"))
    return dict(
        reviewed=reviewed,
        missed_centers=_missed_centers(target, candidate, reviewed["injected"]),
        above_threshold={k: v["score"] >= threshold for k, v in items.items()},
        original_match=clock("original"),
        injection_match=clock("injected"),
        twin_disagreement=inconsistent,
        twin_decisions=[candidate["decision"], twin["decision"]],
        twin_abstention=candidate["decision"] == twin["decision"] == "abstain",
        impostor_planet_calls=sum(
            items[k]["decision"] == "planet" and reviewed[k] for k in IMPOSTORS
        ),
        seconds=sum(p["seconds"] for p in items.values()),
        peak_bytes=max(p["peak_bytes"] for p in items.values()),
    )


def _outcome(report: Document, eligible: bool, contaminated: bool) -> str:
    if not eligible:
        return "unsupported"
    if contaminated:
        return "pre_existing"
    if not report["reviewed"]["injected"]:
        return "not_reviewed"
    if report["injection_match"] == "none":
        return "wrong_clock"
    return str(report["injection_match"])


def _aggregate(rows: list[Document], side: str, submission: Document, held: set[str]) -> Document:
    reports = [r[side] for r in rows]
    eligible = [r for r in rows if r["eligible"]]
    matched = [r for r in rows if r["matched"]]
    return dict(
        method=submission["method"],
        environment=submission["environment"],
        sha256=submission["sha256"],
        reviews=sum(sum(r["reviewed"].values()) for r in reports),
        boundary_ties=len(held),
        controls_above_threshold={k: sum(r["above_threshold"][k] for r in reports) for k in NULLS},
        recovered=sum(r[side]["outcome"] == "exact" for r in eligible),
        missed=sum(r[side]["outcome"] != "exact" for r in eligible),
        missed_centers=sum(r[side]["missed_centers"] for r in eligible),
        aliases=sum(r[side]["outcome"] in ("half", "double") for r in eligible),
        twin_disagreements=sum(r[side]["twin_disagreement"] for r in matched),
        twin_abstentions=sum(r[side]["twin_abstention"] for r in matched),
        impostor_planet_calls=sum(r[side]["impostor_planet_calls"] for r in matched),
        control_reviews={k: sum(r["reviewed"][k] for r in reports) for k in NULLS},
        impostor_reviews={k: sum(r[side]["reviewed"][k] for r in matched) for k in IMPOSTORS},
        seconds=sum(r["seconds"] for r in reports),
        peak_bytes=max(r["peak_bytes"] for r in reports),
    )


def _paired(rows: list[Document], seed: int) -> Document:
    """Resample target groups, conditioning on the already allocated review queue."""
    groups: dict[str, list[float]] = defaultdict(list)
    wins = {"a_only": 0, "b_only": 0, "both": 0, "neither": 0}
    for row in rows:
        if row["eligible"]:
            a = row["a"]["outcome"] == "exact"
            b = row["b"]["outcome"] == "exact"
            groups[row["group"]].append(float(b - a))
            wins[("neither", "a_only", "b_only", "both")[int(a) + 2 * int(b)]] += 1
    delta = [fmean(group) for group in groups.values()]
    interval = None
    if len(delta) >= 2:
        rng = Random(seed)
        draws = sorted(fmean(rng.choices(delta, k=len(delta))) for _ in range(2000))
        interval = [draws[49], draws[1949]]
    return dict(
        **wins,
        groups=len(groups),
        group_mean_delta=fmean(delta) if delta else None,
        interval95=interval,
        small_sample=len(groups) < 10,
    )


def compare(directory: Path, first: Path, second: Path) -> Document:
    public = directory / "curves"
    manifest = manifest_at(public)
    truth = decode(read_input(directory / "truth.json"))
    if fingerprint(truth) != manifest["commitment"]:
        raise CaseError("The private key and method inputs differ.")
    for key in manifest["curves"]:
        curve_at(public, manifest, key)
    a, b = _submission(first, manifest), _submission(second, manifest)
    if a["method"] == b["method"]:
        raise CaseError("Supply two distinct method identifiers.")
    grid = manifest["search"]
    left, left_ties = select(a["predictions"], grid)
    right, right_ties = select(b["predictions"], grid)
    rows = []
    for target in truth["targets"]:
        A = _summary(target, a, left, grid["threshold"])
        B = _summary(target, b, right, grid["threshold"])
        veto = (
            target["control"]["veto"]
            or A["original_match"] != "none"
            or B["original_match"] != "none"
        )
        support = target["support"]["eligible"] and target["control"]["score"] is not None
        for report in (A, B):
            report["outcome"] = _outcome(report, support, veto)
            if not support or veto:
                report["missed_centers"] = None
        rows.append(
            dict(
                target=target["target"],
                group=target["group"],
                stage=target["stage"],
                matched=target["support"]["matched"],
                support=target["support"],
                orbit=target["orbit"],
                eligible=support and not veto,
                pre_existing=support and veto,
                unsupported=not support,
                control=target["control"],
                a=A,
                b=B,
                seconds_delta=B["seconds"] - A["seconds"],
                peak_bytes_delta=B["peak_bytes"] - A["peak_bytes"],
                nulls=target["nulls"],
            )
        )
    return dict(
        study=a["study"],
        search=grid,
        targets=len(rows),
        eligible=sum(row["eligible"] for row in rows),
        pre_existing=sum(row["pre_existing"] for row in rows),
        unsupported=sum(row["unsupported"] for row in rows),
        matched=sum(row["matched"] for row in rows),
        a=_aggregate(rows, "a", a, left_ties),
        b=_aggregate(rows, "b", b, right_ties),
        paired=_paired(rows, truth["seed"]),
        items=rows,
    )
