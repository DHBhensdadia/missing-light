"""Measure survey outcomes only after the predictions have been committed."""

import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import fmean

from .records import Record, read, verify


def alignment(signal: Record, peak: Record, start: float, end: float) -> Record | None:
    """Enumerate actual centres and compare monotone event sequences without wrapping."""
    p = signal["period"]
    epoch = signal["epoch"]
    first = math.ceil((start - epoch) / p)
    last = math.floor((end - epoch) / p)
    if last - first > 10000:
        raise ValueError("Unexpected cycle count")
    times = [epoch + j * p for j in range(first, last + 1)]
    period = peak["period"]
    for label, stride, offset, step in (
        ("exact", 1, 0, 1),
        ("half", 2, 0, 1),
        ("double", 1, 0, 2),
        ("double", 1, 1, 2),
    ):
        centers = times[offset::step]
        if len(centers) < 2:
            continue
        anchor = round((centers[0] - peak["epoch"]) / period)
        errors = [peak["epoch"] + (anchor + j * stride) * period - t for j, t in enumerate(centers)]
        if max(map(abs, errors)) <= signal["hours"] / 96:
            return dict(kind=label, first_s=errors[0] * 86400, last_s=errors[-1] * 86400)
    return None


def select(predictions: Record, keys: list[str], method: str, cap: bool) -> set[str]:
    """Apply an equal maximum burden, leaving an entire tied boundary unreviewed."""
    scores = {k: predictions[k][method]["score"] for k in keys if predictions[k][method]}
    if not cap:
        return {k for k, v in scores.items() if v >= 7}
    limit = len(keys) // 4
    if len(scores) <= limit:
        return set(scores)
    boundary = sorted(scores.values(), reverse=True)[limit]
    return {k for k, v in scores.items() if v > boundary}


def _group(group: Record, predictions: Record, method: str, selected: set[str]) -> Record:
    keys = group["curves"]
    control = keys[0] if len(keys) == 2 else None
    primary = keys[-1]

    def match(key: str | None, signal: Record) -> Record | None:
        if key is None or key not in selected:
            return None
        row = predictions[key]
        return alignment(signal, row[method], row["start"], row["end"])

    options = []
    entries: list[Record] = []
    for i, signal in enumerate(group["signals"]):
        original = match(control, signal)
        found = match(primary, signal)
        entries.append(dict(status="missed", original=original, match=found))
        if found:
            loss = round((abs(found["first_s"]) + abs(found["last_s"])) * 1e6)
            options.append(((found["kind"] != "exact", loss), i))
    # With one submitted peak the exact-first optimum is a single edge, unless tied.
    if options:
        best = min(options)[0]
        winners = [i for value, i in options if value == best]
        for i in winners:
            entry = entries[i]
            if len(winners) > 1:
                entry["status"] = "ambiguous"
            elif entry["original"]:
                entry["status"] = "preexisting"
            else:
                entry["status"] = entry["match"]["kind"]
                peak = predictions[primary][method]
                signal = group["signals"][i]
                if entry["status"] == "exact":
                    entry.update(
                        period_error_s=(peak["period"] - signal["period"]) * 86400,
                        duration_error_h=peak["hours"] - signal["hours"],
                        first_error_s=entry["match"]["first_s"],
                    )
                    if "depth_ppm" in signal:
                        delta = peak["depth_ppm"] - signal["depth_ppm"]
                        entry.update(
                            depth_error_ppm=delta,
                            depth_covered=abs(delta) <= 1.96 * peak["error_ppm"],
                        )
    return dict(
        reviewed=primary in selected,
        control=control in selected if control else None,
        unmatched=primary in selected and not options,
        entries=entries,
        covered_samples=group.get("observed_samples"),
    )


def fraction(hits: int, total: int) -> Record:
    if not total:
        return dict(hits=hits, total=total, rate=None, wilson95=None)
    z = 1.95996398454
    value = hits / total
    middle = (hits + z * z / 2) / (total + z * z)
    half = z * math.sqrt(hits * (1 - value) + z * z / 4) / (total + z * z)
    return dict(
        hits=hits,
        total=total,
        rate=value,
        wilson95=[
            0.0 if hits == 0 else max(0.0, middle - half),
            1.0 if hits == total else min(1.0, middle + half),
        ],
    )


def summarize(results: Record) -> Record:
    signals = [s for g in results.values() for s in g["entries"]]
    counts = Counter(s["status"] for s in signals)
    controls = [g["control"] for g in results.values() if g["control"] is not None]
    exact_groups = sum(any(s["status"] == "exact" for s in g["entries"]) for g in results.values())
    errors = {}
    for name in ("first_error_s", "period_error_s", "duration_error_h", "depth_error_ppm"):
        vals = [s[name] for s in signals if name in s]
        if vals:
            errors[name] = dict(n=len(vals), bias=fmean(vals), mae=fmean(map(abs, vals)))
    measured = [s["depth_covered"] for s in signals if "depth_covered" in s]
    result = dict(
        groups=len(results),
        signals=len(signals),
        outcomes=dict(counts),
        errors=errors,
        no_samples=sum(g["covered_samples"] == 0 for g in results.values()),
        exact_groups=fraction(exact_groups, len(results)),
        reviews=sum(g["reviewed"] for g in results.values()) + sum(controls),
        unassociated=sum(g["unmatched"] for g in results.values()),
        original_alerts=fraction(sum(controls), len(controls)),
        conditional_depth=fraction(sum(measured), len(measured)),
        joint_depth_groups=fraction(sum(measured), len(results)) if controls else None,
    )
    return dict(summary=result, groups=results)


def evaluate(folder: Path, path: Path, expected: str) -> Record:
    frozen = read(path, expected)
    projected = folder / "projected"
    manifest = read(projected / "manifest.json", frozen["manifest"])
    keys = verify(projected, manifest)
    predictions = frozen["predictions"]
    ledger = read(folder / "answers.json", manifest["commitment"])
    covered = sorted(k for g in ledger.values() for k in g["curves"])
    if covered != keys or keys != sorted(predictions):
        raise ValueError("Every observation needs exactly one prediction and one group")
    regimes: dict[str, list[str]] = defaultdict(list)
    for name, g in ledger.items():
        if len(g["curves"]) not in (1, 2) or not g["signals"]:
            raise ValueError("Invalid group")
        regimes[g["regime"]].append(name)
    by_regime: Record = {}
    for regime, names in regimes.items():
        sample = [key for name in names for key in ledger[name]["curves"]]
        out: Record = {}
        for cap in (False, True):
            for method in ("box", "template"):
                selected = select(predictions, sample, method, cap)
                results = {
                    name: _group(ledger[name], predictions, method, selected) for name in names
                }
                if cap and len(selected) > len(sample) // 4:
                    raise ValueError("Review limit exceeded")
                out[method + ("_budget" if cap else "_fixed")] = summarize(results)
        by_regime[regime] = out
    return dict(
        predictions=expected,
        answers=manifest["commitment"],
        manifest=frozen["manifest"],
        regimes=by_regime,
    )
