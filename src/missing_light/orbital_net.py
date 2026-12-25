"""Small 1D convolutional encoders with observed-only denoising and supervised updates."""

from collections import Counter

import numpy as np

from .evidence import CaseError, Document
from .pixel_inputs import Array, Mask

FILTERS = 6
RADIUS = 3
REGIONS = 5
EPOCHS = 32
type Weights = dict[str, Array]
type Windows = dict[str, tuple[Array, Array]]


def signal(batch: list[Document], kind: str) -> tuple[Array, Mask]:
    flux = np.array([row[kind]["values"] for row in batch], dtype=float)
    observed = np.isfinite(flux)
    # Pointwise scaling cannot disclose a masked target through per-star statistics.
    values = np.arcsinh(1000 * (1 - np.where(observed, flux, 1))) / 3
    return values, observed


def patches(values: Array, visible: Mask, kind: str) -> Array:
    streams = []
    for stream in (np.where(visible, values, 0), visible.astype(float)):
        padded = np.pad(
            stream, ((0, 0), (RADIUS, RADIUS)), mode="wrap" if kind == "orbit" else "constant"
        )
        streams.append(np.lib.stride_tricks.sliding_window_view(padded, 2 * RADIUS + 1, axis=1))
    return np.concatenate([*streams, np.ones((*visible.shape, 1))], axis=2)


def windows(batch: list[Document], kinds: list[str]) -> Windows:
    packed: Windows = {}
    for kind in kinds:
        values, visible = signal(batch, kind)
        mask = visible.reshape(len(batch), REGIONS, -1)
        pool = mask / np.maximum(mask.sum(axis=2, keepdims=True), 1)
        packed[kind] = (patches(values, visible, kind), pool)
    return packed


def initialize(seed: int) -> Weights:
    rng = np.random.default_rng(seed)
    return {k: rng.normal(0, 0.2, (2 * (2 * RADIUS + 1) + 1, FILTERS)) for k in ("local", "orbit")}


def encode_batch(inputs: Windows, weights: Weights) -> tuple[Array, Weights]:
    blocks = []
    hidden: Weights = {}
    for k, (x, pool) in inputs.items():
        h = np.tanh(x @ weights[k])
        hidden[k] = h
        pooled = (h.reshape(*pool.shape, FILTERS) * pool[..., None]).sum(axis=2)
        blocks.append(pooled.reshape(len(x), -1))
    return np.concatenate(blocks, axis=1), hidden


def adam(params: Weights, grads: Weights, m: Weights, v: Weights, step: int) -> None:
    for key, g in grads.items():
        m[key] = 0.9 * m.get(key, np.zeros_like(g)) + 0.1 * g
        v[key] = 0.999 * v.get(key, np.zeros_like(g)) + 0.001 * g * g
        params[key] -= (
            0.018 * (m[key] / (1 - 0.9**step)) / (np.sqrt(v[key] / (1 - 0.999**step)) + 1e-8)
        )


def reconstruct(x: Array, y: Array, params: Weights) -> tuple[float, Weights]:
    h = np.tanh(x @ params["kernel"])
    residual = h @ params["decoder"] - y
    gradient = 2 * residual / len(y)
    delta = gradient[:, None] * params["decoder"] * (1 - h * h)
    return float(np.mean(residual**2)), dict(kernel=x.T @ delta, decoder=h.T @ gradient)


def pretrain(batch: list[Document], seed: int) -> tuple[Weights, Document]:
    rng = np.random.default_rng(seed)
    weights = initialize(seed)
    losses: Document = {}
    for kind in weights:
        values, observed = signal(batch, kind)
        params = dict(kernel=weights[kind], decoder=rng.normal(0, 0.1, FILTERS))
        m: Weights = {}
        v: Weights = {}

        # Fix a diagnostic mask for before/after on the training pool. No early stopping.
        def examples(
            mask: Mask, k: str = kind, z: Array = values, known: Mask = observed
        ) -> tuple[Array, Array]:
            return patches(z, known & ~mask, k)[mask], z[mask]

        def hide(known: Mask = observed) -> Mask:
            hidden = known & (rng.random(known.shape) < 0.20)
            if not hidden.any():
                hidden.flat[np.flatnonzero(known)[0]] = True
            return hidden

        check = examples(hide())
        initial = reconstruct(*check, params)[0]
        for step in range(1, EPOCHS + 1):
            _, grad = reconstruct(*examples(hide()), params)
            adam(params, grad, m, v, step)
        losses[kind] = dict(
            before=initial, after=reconstruct(*check, params)[0], masked=len(check[1])
        )
    return weights, losses


def diagnostics(
    batch: list[Document], families: list[str], scales: Document | None = None
) -> tuple[Array, Document]:
    """An absent family contributes nothing to the logit. It has no artificial reading."""
    result: Document = {} if scales is None else scales
    blocks = []
    for family in families:
        valid = [i for i, r in enumerate(batch) if r["diagnostics"][family] is not None]
        data = np.array([batch[i]["diagnostics"][family] for i in valid], dtype=float)
        if scales is None and len(valid) >= 2:
            result[family] = dict(
                center=data.mean(axis=0).tolist(),
                scale=np.maximum(data.std(axis=0), 1e-8).tolist(),
                n=len(valid),
            )
        if family in result:
            spec = result[family]
            block = np.zeros((len(batch), len(spec["center"])))
            if valid:
                block[valid] = np.clip((data - spec["center"]) / spec["scale"], -5, 5)
            blocks.append(block)
    return np.concatenate(blocks, axis=1) if blocks else np.empty((len(batch), 0)), result


def design(inputs: Windows, extra: Array, params: Weights) -> tuple[Array, Weights]:
    features, hidden = encode_batch(inputs, params)
    return np.column_stack((features, extra, np.ones(len(features)))), hidden


def logistic(z: Array) -> Array:
    return 0.5 + 0.5 * np.tanh(z / 2)


def loss(
    inputs: Windows, extra: Array, params: Weights, y: Array, mass: Array
) -> tuple[float, Weights]:
    matrix, hidden = design(inputs, extra, params)
    z = matrix @ params["head"]
    delta = (logistic(z) - y) * mass
    gradients = {"head": matrix.T @ delta}
    for i, (k, (x, pool)) in enumerate(inputs.items()):
        head = params["head"][i * REGIONS * FILTERS : (i + 1) * REGIONS * FILTERS].reshape(
            REGIONS, FILTERS
        )
        upstream = pool[..., None] * head[None, :, None, :] * delta[:, None, None, None]
        change = upstream.reshape(hidden[k].shape) * (1 - hidden[k] ** 2)
        gradients[k] = np.einsum("nbf,nbh->fh", x, change)
    return float(mass @ (np.logaddexp(0, z) - y * z)), gradients


def equal_mass(groups: list[str]) -> Array:
    count = Counter(groups)
    return np.array([1 / len(count) / count[g] for g in groups])


def learn(
    batch: list[Document],
    meta: list[Document],
    kinds: list[str],
    families: list[str],
    seed: int,
    initial: Weights | None = None,
    epochs: int = EPOCHS,
) -> tuple[Weights, Document]:
    inputs = windows(batch, kinds)
    extra, scales = diagnostics(batch, families)
    y = np.array([r["label"] for r in meta], dtype=float)
    mass = equal_mass([r["group"] for r in meta])
    base = initialize(seed) if initial is None else initial
    params = {k: base[k].copy() for k in kinds}
    dim = len(kinds) * FILTERS * REGIONS + extra.shape[1] + 1
    if "head" in base:
        params["head"] = base["head"].copy()
    else:
        params["head"] = np.random.default_rng(seed + 1).normal(0, 0.08, dim)
    m: Weights = {}
    v: Weights = {}
    start = loss(inputs, extra, params, y, mass)[0]
    for step in range(1, epochs + 1):
        _, grad = loss(inputs, extra, params, y, mass)
        adam(params, grad, m, v, step)
    return params, dict(
        kinds=kinds,
        families=families,
        scales=scales,
        epochs=epochs,
        before=start,
        after=loss(inputs, extra, params, y, mass)[0],
    )


def predict(batch: list[Document], fit: Document) -> Array:
    params = {k: np.asarray(w, dtype=float) for k, w in fit["weights"].items()}
    if not all(np.isfinite(a).all() for a in params.values()):
        raise CaseError("Nonfinite model weights.")
    extra, _ = diagnostics(batch, fit["families"], fit["scales"])
    matrix, _ = design(windows(batch, fit["kinds"]), extra, params)
    return logistic(matrix @ params["head"])
