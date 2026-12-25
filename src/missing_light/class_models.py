"""Small multiclass histogram trees and independent temperature calibration."""

from collections.abc import Callable

import numpy as np

from .class_inputs import ARMS, LIMITS, TASKS, usable
from .evidence import CaseError, Document
from .pixel_inputs import Array, Mask

ROUNDS = 24
type Indices = np.typing.NDArray[np.intp]


def probabilities(z: Array) -> Array:
    exponent = np.exp(z - z.max(axis=1, keepdims=True))
    return exponent / exponent.sum(axis=1, keepdims=True)


def temperature(logits: Array, labels: Array) -> float:
    """Minimize convex log loss in inverse temperature; retain unity on a flat curve."""
    if np.all(np.ptp(logits, axis=1) < 1e-12):
        return 1.0
    correct = logits[np.arange(len(labels)), labels.astype(int)]
    low, high = 0.1, 5.0
    for _ in range(48):
        inverse = (low + high) / 2
        mean = np.sum(probabilities(logits * inverse) * logits, axis=1)
        if (mean - correct).sum() > 0:
            high = inverse
        else:
            low = inverse
    return 2 / (low + high)


def rules(task: str, data: list[Document]) -> Array:
    output = []
    for row in data:
        x = row["features"]
        weak = (
            x["snr"] < 7 or x["events"] < 2 or x.get("noise", 1) > 2 or x.get("dominance", 0) > 0.9
        )
        if task == "location":
            offset = x["offset_sigma"]
            choice = 1 if offset >= 3 else 0
        elif task == "reliability":
            choice = int(weak)
        else:
            deep = x["depth_ppm"] > 40000 or x.get("ingress", 0) > 0.38
            choice = 2 if weak or x.get("asymmetry", 0) > 4 else 1 if deep else 0
        output.append([2.0 if i == choice else 0.0 for i in range(len(TASKS[task]))])
    return np.array(output, dtype=float)


def matrix(data: list[Document], defaults: Document) -> Array:
    # Feature order must survive sorted JSON serialization.
    return np.asarray(
        [[r["features"].get(k, defaults[k]) for k in sorted(defaults)] for r in data], dtype=float
    )


def _tree(
    x: Array,
    bins: list[Indices],
    edges: list[Array],
    grad: Array,
    hess: Array,
    keep: Mask,
    depth: int,
) -> Document:
    g, h = grad[keep].sum(axis=0), hess[keep].sum(axis=0)
    parent = float(np.sum(g * g / (h + 1)))
    best = 0.0001
    split = None
    if depth < 2 and keep.sum() >= 10:
        for i, limits in enumerate(edges):
            if not len(limits):
                continue
            j = bins[i][keep].astype(int)
            counts = np.bincount(j, minlength=len(limits) + 1).cumsum()[:-1]
            valid = (counts >= 5) & (counts <= len(j) - 5)
            if not valid.any():
                continue

            def prefix(values: Array, idx: Indices = j, n: int = len(limits)) -> Array:
                sums = np.zeros((n + 1, values.shape[1]))
                np.add.at(sums, idx, values[keep])
                return sums.cumsum(axis=0)[:-1]

            a, b = prefix(grad), prefix(hess)
            gains = (a * a / (b + 1) + (g - a) ** 2 / (np.maximum(0, h - b) + 1)).sum(
                axis=1
            ) - parent
            gains[~valid] = -np.inf
            k = int(np.argmax(gains))
            if gains[k] > best:
                best = float(gains[k])
                split = (i, float(limits[k]))
    if split is None:
        return dict(value=(0.18 * np.clip(g / (h + 1), -2, 2)).tolist())
    column, cut = split
    left = x[:, column] <= cut
    return dict(
        column=column,
        cut=cut,
        left=_tree(x, bins, edges, grad, hess, keep & left, depth + 1),
        right=_tree(x, bins, edges, grad, hess, keep & ~left, depth + 1),
    )


def increment(tree: Document, x: Array, n: int, depth: int = 0) -> Array:
    if "value" in tree:
        value = np.asarray(tree["value"], dtype=float)
        if value.shape != (n,) or not np.isfinite(value).all() or np.any(abs(value) > 0.37):
            raise CaseError("Invalid leaf scores.")
        return np.broadcast_to(value, (len(x), n))
    if depth >= 2 or not 0 <= tree["column"] < x.shape[1]:
        raise CaseError("Invalid split.")
    left = x[:, tree["column"]] <= tree["cut"]
    return np.where(
        left[:, None],
        increment(tree["left"], x, n, depth + 1),
        increment(tree["right"], x, n, depth + 1),
    )


type Checkpoint = Callable[[str, str, int, Callable[[], Document]], Document]


def train(
    x: Array, y: Array, n: int, arm: str, seed: int, task: str, checkpoint: Checkpoint | None
) -> Document:
    indicator = np.eye(n)[y.astype(int)]
    weights = np.ones(len(y))
    counts = indicator.sum(axis=0)
    if arm == "weighted":
        weights = len(y) / (n * counts[y.astype(int)])
    elif arm == "balanced":
        rng = np.random.default_rng(seed)
        selected = np.concatenate(
            [rng.choice(np.flatnonzero(y == i), len(y) // n, replace=True) for i in range(n)]
        )
        x, indicator = x[selected], indicator[selected]
        weights = np.ones(len(x))
    prior = np.average(indicator, axis=0, weights=weights)
    z = np.tile(np.log(prior), (len(x), 1))
    cuts = [np.unique(np.quantile(col, np.arange(1, 16) / 16)) for col in x.T]
    bins = [np.searchsorted(edges, col, side="left") for edges, col in zip(cuts, x.T, strict=True)]

    def grow() -> Document:
        p = probabilities(z)
        return _tree(
            x,
            bins,
            cuts,
            (indicator - p) * weights[:, None],
            p * (1 - p) * weights[:, None],
            np.ones(len(x), dtype=bool),
            0,
        )

    forest = []
    for step in range(1, ROUNDS + 1):
        tree = grow() if checkpoint is None else checkpoint(task, arm, step, grow)
        z += increment(tree, x, n)
        forest.append(tree)
    return dict(prior=prior.tolist(), trees=forest)


def logits(model: Document, arm: str, data: list[Document]) -> Array:
    fit = model["arms"][arm]
    if arm == "rules":
        return rules(model["task"], data)
    x = matrix(data, model["defaults"])
    if len(fit["trees"]) != ROUNDS:
        raise CaseError("Truncated ensemble.")
    prior = np.asarray(fit["prior"])
    z = np.tile(np.log(prior), (len(x), 1))
    for tree in fit["trees"]:
        z += increment(tree, x, len(prior))
    return z


def predict(model: Document, arm: str, data: list[Document]) -> tuple[Array, Array, Array]:
    fit = model["arms"][arm]
    raw = logits(model, arm, data)
    base = np.array(model["calibration_prior"])
    corrected = raw + np.log(base / fit["prior"])
    scaled = corrected / fit["temperature"]
    shifted = scaled + np.log(np.array(model["deployment"]) / base)
    return probabilities(raw), probabilities(scaled), probabilities(shifted)


def task_samples(
    task: str, training: list[Document], calibration: list[Document]
) -> tuple[Document, list[Document], Array, list[Document], Array]:
    classes = TASKS[task]
    n = len(classes)

    def select(sample: list[Document]) -> tuple[list[Document], Array, Document]:
        used = [r for r in sample if usable(r, task) and r["labels"].get(task) is not None]
        y = np.array([classes.index(r["labels"][task]) for r in used], dtype=float)
        counts = [int((y == i).sum()) for i in range(n)]
        groups = [len({r["group"] for r in used if r["labels"][task] == k}) for k in classes]
        return used, y, dict(rows=counts, groups=groups)

    data, y, counts = select(training)
    cal, truth, support = select(calibration)
    model: Document = dict(
        task=task, classes=classes, training=counts, calibration=support, arms={}
    )
    if min(counts["groups"]) < 5 or min(support["groups"]) < 3:
        model["reason"] = "Insufficient independent labels for training or calibration."
    return model, data, y, cal, truth


def fit_task(
    task: str,
    training: list[Document],
    calibration: list[Document],
    plan: Document,
    checkpoint: Checkpoint | None = None,
) -> Document:
    model, data, y, cal, truth = task_samples(task, training, calibration)
    if "reason" in model:
        return model
    classes = TASKS[task]
    n = len(classes)
    fields = (
        ["offset_sigma", "snr"]
        if task == "location"
        else [k for k in LIMITS if k != "offset_sigma"]
    )
    defaults = {}
    for k in fields:
        values = [r["features"][k] for r in data if k in r["features"]]
        if values:
            defaults[k] = float(np.median(values))
    base = np.array(model["calibration"]["rows"]) / len(cal)
    priors = plan["priors"].get(task)
    target = [priors[k] for k in classes] if priors else base.tolist()
    model.update(
        defaults=defaults,
        calibration_prior=base.tolist(),
        deployment=target,
        prior_source="declared" if priors else "calibration",
    )
    x = matrix(data, defaults)
    for arm in ARMS:
        fit = (
            dict(prior=base.tolist())
            if arm == "rules"
            else train(x, y, n, arm, plan["seed"], task, checkpoint)
        )
        model["arms"][arm] = fit
        z = logits(model, arm, cal) + np.log(base / fit["prior"])
        fit["temperature"] = temperature(z, truth)
    return model
