"""Keep recovery, prediction, probability quality and review capacity distinct."""

from collections import Counter, defaultdict

import numpy as np

from .class_inputs import TASKS, usable
from .class_models import predict
from .evidence import Document


def ratio(a: float, b: float) -> float | None:
    return float(a / b) if b else None


def curve(points: list[tuple[float, bool, float]]) -> Document:
    """One point per score threshold. Entire ties enter together."""
    levels: dict[float, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for score, hit, w in points:
        levels[score][int(hit)] += w
    total = sum(v[1] for v in levels.values())
    path = []
    area = positive = selected = 0.0
    for score, (false, true) in sorted(levels.items(), reverse=True):
        selected += true + false
        positive += true
        path.append([score, positive / selected, ratio(positive, total)])
        area += positive / selected * true
    return dict(points=path, average_precision=ratio(area, total))


def queue(
    pairs: list[tuple[float, int]], capacity: int, floor: float
) -> tuple[list[int], list[int]]:
    levels: dict[float, list[int]] = defaultdict(list)
    for score, index in pairs:
        if score >= floor:
            levels[score].append(index)
    selected: list[int] = []
    for _, indices in sorted(levels.items(), reverse=True):
        if len(selected) == capacity:
            break
        if len(selected) + len(indices) > capacity:
            return selected, indices
        selected.extend(indices)
    return selected, []


def calibration(entries: list[Document], classes: list[str]) -> Document:
    # Every row here has a measurement and a label for the current task.
    n = len(entries)
    briers = {}
    for key in ("raw", "calibrated", "p"):
        total = sum(
            sum(
                (value - int(k == row["truth"])) ** 2
                for value, k in zip(row[key], classes, strict=True)
            )
            for row in entries
        )
        briers[key] = ratio(total, n)
    groups = len({r["group"] for r in entries})
    bins = []
    for i, label in enumerate(classes):
        band = []
        for j in range(10):
            items = [r for r in entries if min(9, int(10 * r["p"][i])) == j]
            count = len(items)
            hits = sum(r["truth"] == label for r in items)
            band.append(
                dict(
                    count=count,
                    groups=len({r["group"] for r in items}),
                    hits=hits,
                    predicted=ratio(sum(r["p"][i] for r in items), count),
                    observed=ratio(hits, count),
                )
            )
        bins.append(band)
    return dict(
        n=n,
        groups=groups,
        brier=briers,
        bins=bins,
        prevalence=[ratio(sum(r["truth"] == k for r in entries), n) for k in classes],
    )


def predict_rows(
    model: Document, arm: str, sample: list[Document], threshold: float
) -> list[Document]:
    """Score ordered measurements before consulting any reference labels."""
    task = model["task"]
    classes = TASKS[task]
    indices = [i for i, r in enumerate(sample) if usable(r, task) and model["arms"]]
    scored: dict[int, Document] = {}
    if indices:
        raw, cal, p = predict(model, arm, [sample[i] for i in indices])
        for j, i in enumerate(indices):
            winner = int(np.argmax(p[j]))
            decision = (
                classes[winner]
                if p[j, winner] >= threshold and (np.count_nonzero(p[j] == p[j, winner]) == 1)
                else "abstain"
            )
            scored[i] = dict(
                raw=raw[j].tolist(), calibrated=cal[j].tolist(), p=p[j].tolist(), decision=decision
            )
    return [
        scored.get(i, dict(decision="missed" if r["features"] is None else "unavailable"))
        for i, r in enumerate(sample)
    ]


def evaluate(model: Document, arm: str, sample: list[Document], plan: Document) -> Document:
    task = model["task"]
    classes = TASKS[task]
    n = len(classes)
    threshold = plan["threshold"]
    decisions = predict_rows(model, arm, sample, threshold)
    scored = {i: row for i, row in enumerate(decisions) if "p" in row}
    confusion = np.zeros((n, n + 3), dtype=int)
    columns = [*classes, "abstain", "unavailable", "missed"]
    for i, r in enumerate(sample):
        row = decisions[i]
        label = r["labels"].get(task)
        row.update(index=i, truth=label, group=r["group"], segment=r["segment"])
        if label is not None:
            confusion[classes.index(label), columns.index(row["decision"])] += 1
    labelled = [row for row in scored.values() if row["truth"] is not None]
    counts = Counter(row["truth"] for row in labelled)
    weights = {}
    if all(counts[k] for k in classes):
        weights = {
            k: model["deployment"][j] * len(labelled) / counts[k] for j, k in enumerate(classes)
        }
    by_class = []
    for j, k in enumerate(classes):
        predictions = [(row["p"][j], idx) for idx, row in scored.items()]
        selected, held = queue(predictions, plan["capacity"], threshold)
        verified = [decisions[i] for i in selected if decisions[i]["truth"] is not None]
        hits = sum(r["truth"] == k for r in verified)
        reviewed = dict(
            selected=selected,
            held=held,
            known=len(verified),
            hits=hits,
            precision=ratio(hits, len(verified)),
            bounds=[
                ratio(hits, len(selected)),
                ratio(hits + len(selected) - len(verified), len(selected)),
            ],
        )
        policies = []
        for cut in sorted({0.0, threshold, 0.9}):
            ids, tie = queue(predictions, plan["capacity"], cut)
            known = [decisions[i]["truth"] for i in ids if decisions[i]["truth"] is not None]
            policies.append(
                dict(
                    floor=cut,
                    load=len(ids),
                    held=len(tie),
                    known=len(known),
                    hits=known.count(k),
                    precision=ratio(known.count(k), len(known)),
                )
            )
        # Apply exactly the same scores and decision floor to a standardized mix.
        projected = None
        if weights:
            levels: dict[float, list[float]] = defaultdict(lambda: [0.0, 0.0])
            for row in labelled:
                if row["p"][j] >= threshold:
                    levels[row["p"][j]][int(row["truth"] == k)] += weights[row["truth"]]
            budget = plan["capacity"] * len(labelled) / len(scored)
            good = cost = 0.0
            for _, (no, yes) in sorted(levels.items(), reverse=True):
                if cost + no + yes > budget + 1e-9:
                    break
                cost += no + yes
                good += yes
            accepted = Counter(r["truth"] for r in verified)
            projected = dict(
                equal_mix_precision=ratio(
                    hits / counts[k], sum(accepted[label] / counts[label] for label in classes)
                ),
                fixed_selection_precision=ratio(
                    hits * weights[k], sum(accepted[label] * weights[label] for label in classes)
                ),
                capacity=budget,
                load=cost,
                precision=ratio(good, cost),
                curve=curve([(r["p"][j], r["truth"] == k, weights[r["truth"]]) for r in labelled]),
            )
        correct = int(confusion[j, j])
        by_class.append(
            dict(
                label=k,
                precision=ratio(correct, int(confusion[:, j].sum())),
                recall=ratio(correct, int(confusion[j, : n + 1].sum())),
                end_to_end=ratio(correct, int(confusion[j, :].sum())),
                review=reviewed,
                policies=policies,
                projection=projected,
                curve=curve([(r["p"][j], r["truth"] == k, 1.0) for r in labelled]),
            )
        )
    groups = {
        segment: calibration([r for r in labelled if r["segment"] == segment], classes)
        for segment in sorted({r["segment"] for r in sample})
    }
    counts_all = Counter(row["decision"] for row in decisions)
    errors = sum(r["decision"] in classes and r["decision"] != r["truth"] for r in labelled)
    return dict(
        predictions=decisions,
        columns=columns,
        confusion=confusion.tolist(),
        by_class=by_class,
        calibration=calibration(labelled, classes),
        segments=groups,
        total=len(sample),
        scored=len(scored),
        unknown=sum(r["truth"] is None for r in decisions),
        missed=counts_all["missed"],
        unavailable=counts_all["unavailable"],
        abstained=counts_all["abstain"],
        abstention=ratio(counts_all["abstain"], len(scored)),
        mistakes=errors,
    )
