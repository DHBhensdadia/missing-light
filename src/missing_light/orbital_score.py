"""Evaluate on unseen systems, preserving ties and repeated products."""

from collections import defaultdict
from pathlib import Path

import numpy as np

from . import orbital_net as net
from .class_metrics import curve, queue
from .evidence import CaseError, Document, decode, fields, read_input
from .job_plan import fingerprint
from .orbital_data import Study
from .orbital_fit import FORMAT, PROBES, embeddings, probe_label


def auc(y: list[int], scores: list[float]) -> float | None:
    a = np.array([s for s, c in zip(scores, y, strict=True) if c == 1])
    b = np.array([s for s, c in zip(scores, y, strict=True) if c == 0])
    if not len(a) or not len(b):
        return None
    diff = a[:, None] - b[None, :]
    return float(np.mean((diff > 0) + 0.5 * (diff == 0)))


def check_probes(study: Study, model: Document) -> Document:
    batch = study.views["nominal"]
    result: Document = {}
    for arm, probe in model["probes"].items():
        weights = {k: np.asarray(v, dtype=float) for k, v in probe["weights"].items()}
        matrix = embeddings(batch, weights)
        result[arm] = {}
        for question in PROBES:
            spec = probe["classifiers"].get(question)
            if spec is None:
                result[arm][question] = None
                continue
            values = (matrix - np.array(spec["center"])) @ np.array(spec["coef"])
            cells: dict[tuple[str, int], list[float]] = defaultdict(list)
            for i, m in enumerate(study.info):
                label = probe_label(m, question)
                if batch[i]["supported"] and label is not None:
                    cells[m["group"], label].append(float(values[i]))
            labels = [key[1] for key in cells]
            predictions = [float(np.mean(v)) for v in cells.values()]
            result[arm][question] = dict(
                auc=auc(labels, predictions),
                groups=len({k[0] for k in cells}),
                positives=labels.count(1),
                negatives=labels.count(0),
            )
    return result


def heuristic(view: Document) -> float:
    """Rank a clear central dip above a comparable half-orbit eclipse."""
    near = np.asarray(view["local"]["values"], dtype=float)
    orbit = np.asarray(view["orbit"]["values"], dtype=float)
    center = near[abs(np.arange(len(near)) - len(near) // 2) <= len(near) // 10]
    secondary = np.r_[orbit[:4], orbit[-4:]]
    # An observation exactly at last contact falls in the next half-open bin.
    if not np.isfinite(center).any():
        center = near[[len(near) // 2 + len(near) // 10 + 1]]
    primary = max(0, 1 - float(np.median(center[np.isfinite(center)])))
    rival = (
        max(0, 1 - float(np.min(secondary[np.isfinite(secondary)])))
        if np.isfinite(secondary).any()
        else 0
    )
    return primary / (primary + rival + 0.0001)


def rank(y: list[int], scores: list[float]) -> float | None:
    if len(set(y)) < 2:
        return None
    result: float = curve([(s, c == 1, 1.0) for s, c in zip(scores, y, strict=True)])[
        "average_precision"
    ]
    return result


def comparison(y: list[int], scores: list[float], reference: list[float], seed: int) -> Document:
    base = rank(y, reference)
    ap = rank(y, scores)
    if base is None or ap is None:
        return dict(delta=None, interval=None, replicates=0)
    rng = np.random.default_rng(seed)
    changes = []
    for indices in rng.integers(0, len(y), size=(200, len(y))):
        labels = [y[i] for i in indices]
        a = rank(labels, [scores[i] for i in indices])
        b = rank(labels, [reference[i] for i in indices])
        if a is not None and b is not None:
            changes.append(a - b)
    return dict(
        delta=ap - base,
        interval=np.quantile(changes, [0.025, 0.975]).tolist() if changes else None,
        replicates=len(changes),
    )


type Scores = dict[str, list[float | None]]


def summarize(
    info: list[Document],
    indices: list[int],
    scores: Scores,
    capacity: int,
    seed: int,
    *,
    resample: bool,
) -> Document:
    groups: dict[str, list[int]] = defaultdict(list)
    for i in indices:
        groups[info[i]["group"]].append(i)
    supported = {
        g: [i for i in ids if scores["paired"][i] is not None] for g, ids in groups.items()
    }
    names = [g for g in groups if supported[g]]
    truth = [info[supported[g][0]]["label"] for g in names]
    known = [i for i, y in enumerate(truth) if y is not None]
    labels = [truth[i] for i in known]
    values = {
        arm: [float(np.mean([series[i] for i in supported[g]])) for g in names]
        for arm, series in scores.items()
    }
    results: Document = {}
    for key, series in values.items():
        ranked = [series[i] for i in known]
        selected, held = queue([(s, i) for i, s in enumerate(series)], capacity, 0)
        hits = sum(truth[i] == 1 for i in selected)
        checked = sum(truth[i] is not None for i in selected)
        comp = (
            comparison(labels, ranked, [values["paired"][i] for i in known], seed)
            if resample
            else None
        )
        results[key] = dict(
            ap=rank(labels, ranked),
            auc=auc(labels, ranked),
            vs_paired=comp,
            selected=[names[i] for i in selected],
            held=len(held),
            hits=hits,
            known=checked,
        )
    return dict(
        total=len(groups),
        supported=len(names),
        labelled=len(labels),
        positive=labels.count(1),
        methods=results,
    )


def score(study: Study, path: Path) -> Document:
    wrapper = fields(decode(read_input(path)), {"model", "checksum"})
    model = wrapper["model"]
    if (
        not isinstance(model, dict)
        or model.get("version") != FORMAT
        or fingerprint(model) != wrapper["checksum"]
    ):
        raise CaseError("Invalid orbital model version or checksum.")
    if study.exclusions.intersection(model["exclusions"]):
        raise CaseError("Test observations overlap training, pretraining or related systems.")
    info = study.info
    ids = [i for i, m in enumerate(info) if m["mission"] == "TESS"]
    if not ids:
        raise CaseError("Include held-out TESS observations.")
    slices: dict[str, list[int]] = defaultdict(list)
    for i in ids:
        m = info[i]
        slices[f"{m['product']} · {m['cadence']:g} s"].append(i)
    if len(slices) > 16:
        raise CaseError("Use up to 16 TESS product and cadence combinations.")
    conditions: Document = {}
    views = study.views
    for test in ("nominal", "drift", "gap", "no_image"):
        batch = views["nominal" if test == "no_image" else test]
        if test == "no_image":
            batch = [dict(r, diagnostics=dict(r["diagnostics"], image=None)) for r in batch]
        scores: Scores = {}
        for key, fit in model["models"].items():
            if fit["coarse"] and test not in ("nominal", "no_image"):
                continue
            values = net.predict(views["coarse"] if fit["coarse"] else batch, fit)
            scores[key] = [
                float(s) if v["supported"] else None for s, v in zip(values, batch, strict=True)
            ]
        scores["rule"] = [heuristic(v) if v["supported"] else None for v in batch]

        def summary(indices: list[int], predictions: Scores = scores) -> Document:
            return summarize(
                info, indices, predictions, model["capacity"], model["seed"], resample=False
            )

        overall = summarize(
            info, ids, scores, model["capacity"], model["seed"], resample=test == "nominal"
        )
        conditions[test] = dict(
            scores=scores,
            overall=overall,
            products={key: summary(indices) for key, indices in slices.items()},
        )
    # Measure perturbation on the exact rows that survived both folds.
    for test in ("drift", "gap", "no_image"):
        other = conditions[test]
        original = conditions["nominal"]
        common = [
            i
            for i in ids
            if other["scores"]["paired"][i] is not None
            and original["scores"]["paired"][i] is not None
        ]
        matched = {}
        for name, run in (("original", original), ("changed", other)):
            matched[name] = summarize(
                info, common, run["scores"], model["capacity"], model["seed"], resample=False
            )
        other["matched"] = matched
    fits = {
        k: {f: v for f, v in value.items() if f != "weights"}
        for k, value in model["models"].items()
    }
    return dict(
        version="orbital-comparison/1",
        model=wrapper["checksum"],
        training=model["source"],
        test=study.key,
        source=study.source,
        capacity=model["capacity"],
        counts=model["counts"],
        fits=fits,
        history=model["history"],
        unavailable=model["unavailable"],
        info=[dict(m, slice=f"{m['product']} · {m['cadence']:g} s") for m in info],
        views=views,
        conditions=conditions,
        probes=check_probes(study, model),
    )
