"""Fit a centre detector, then learn its selected-event errors on fresh simulations."""

from pathlib import Path

import numpy as np

from .event_sequence import WIDTHS, Curve, noise, overlap, peaks, scan, train, windows
from .event_shape import measure, trapezoid
from .evidence import CaseError, Document, decode, fields, integer, read_input
from .job_plan import fingerprint
from .orbital_net import Weights
from .pixel_inputs import Array

VERSION = "event-model/1"
NEIGHBORS = 32
TARGET = 0.90


def simulate(rng: np.random.Generator, kind: str) -> tuple[Curve, Array]:
    step = float(rng.choice([2, 5, 10, 15, 20, 30])) / 60
    t = np.arange(0, 36, step)
    t = t[rng.random(len(t)) > 0.06]
    t += rng.uniform(-0.015, 0.015, len(t)) * step
    exp = np.full_like(t, 0.93 * step)
    h = rng.uniform(11, 25)
    d = rng.uniform(1, 6.8)
    depth = np.exp(rng.uniform(np.log(0.0003), np.log(0.018)))
    std = rng.uniform(0.00018, 0.0014)
    f = 1 + std * rng.normal(size=len(t)) + rng.uniform(-0.0001, 0.0001) * (t - h)
    f += std * rng.uniform(0, 1.2) * np.sin((t - h) / rng.uniform(2, 8) + rng.uniform(-3, 3))
    if kind == "dip":
        f -= depth * trapezoid((t - h) / d, exp / d, np.array(rng.uniform(0.06, 0.45)))
    elif kind == "step":
        f[t > h] -= depth
    elif kind == "spike":
        f[np.argmin(abs(t - h))] -= depth
    return Curve(t, f, exp, noise(t, f)), np.array([h, d, depth])


def examples(rng: np.random.Generator) -> tuple[Array, Array]:
    xs, ys = [], []
    for j in range(720):
        kind = ("step", "spike", "quiet", "dip", "dip", "dip")[j % 6]
        c, (h, d, depth) = simulate(rng, kind)
        # Oversample offsets close to a transit and wrong-width windows on the same dip.
        centers = h + d * np.r_[rng.uniform(-0.15, 0.15, 12), rng.uniform(-1.5, 1.5, 28)]
        idx = np.searchsorted(c.t, centers)
        idx = np.clip(idx, 1, len(c.t) - 1)
        idx -= abs(c.t[idx - 1] - centers) < abs(c.t[idx] - centers)
        w = rng.choice(WIDTHS, len(idx))
        w[:10] = WIDTHS[int(np.argmin(abs(np.log(np.array(WIDTHS) / d))))]
        x, _, ok = windows(c, c.t[idx], w)
        y = (kind == "dip") & (abs(c.t[idx] - h) < d * 0.18) & (abs(np.log(w / d)) < 0.36)
        if kind == "dip" and depth / c.sigma * np.sqrt(d / np.median(c.exp)) < 4:
            continue
        xs.append(x[ok])
        ys.append(y[ok])
    return np.vstack(xs), np.concatenate(ys).astype(float)


def features(fit: Document) -> Array:
    return np.array(
        [
            np.log(fit["hours"]),
            np.log(fit["depth"]),
            np.log(fit["snr"]),
            fit["ingress"],
            np.log(fit["ratio"]),
            fit["gap"],
            np.log(max(0.01, fit["scatter"])),
        ]
    )


def errors(fit: Document, truth: Array) -> Array:
    return np.array(
        [
            (truth[0] - fit["hour"]) / fit["hours"],
            np.log(truth[1] / fit["hours"]),
            np.log(truth[2] / fit["depth"]),
        ]
    )


def library(
    rng: np.random.Generator, count: int, weights: Weights, cut: float
) -> tuple[Array, Array]:
    x, y = [], []
    for _ in range(count):
        c, truth = simulate(rng, "dip")
        events, _ = peaks(c, scan(c, weights)[0], cut)
        for event in events:
            if overlap(event["hour"] - truth[0], event["hours"], truth[1]) < 0.3:
                continue
            fit = measure(c, event)
            if fit and not fit["flags"]:
                x.append(features(fit))
                y.append(errors(fit, truth))
            break
    if len(x) < 50:
        raise CaseError("Insufficient recovered calibration or reference events.")
    return np.stack(x), np.stack(y)


def neighbors(row: Array, bank: Array, scale: Array) -> tuple[np.typing.NDArray[np.intp], float]:
    distance = np.sum(((bank - row) / scale) ** 2, axis=1)
    ids = np.argsort(distance, kind="stable")[:NEIGHBORS]
    return ids, float(np.sqrt(distance[ids[-1]]))


def offsets(samples: Array) -> tuple[Array, Array]:
    middle = np.median(samples, axis=0)
    width = np.maximum(1.4826 * np.median(abs(samples - middle), axis=0), [0.012, 0.055, 0.028])
    return middle, width


def calibrate(residuals: list[float]) -> float:
    rank = int(np.ceil((len(residuals) + 1) * TARGET))
    if len(residuals) < 40:
        raise CaseError("Insufficient events in the simulation domain.")
    return float(sorted(residuals)[rank - 1])


def fit(seed: int) -> Document:
    streams = np.random.SeedSequence(seed).spawn(4)
    learn, null, reference, cal = (np.random.default_rng(s) for s in streams)
    x, y = examples(learn)
    weights, history = train(x, y, learn)
    maxima = np.array(
        [[np.max(z) for z in scan(simulate(null, "quiet")[0], weights)] for _ in range(100)]
    )
    cuts = np.quantile(maxima, 0.95, axis=0, method="higher")
    bank, targets = library(reference, 720, weights, float(cuts[0]))
    scale = np.maximum(np.std(bank, axis=0), [0.25, 0.5, 0.5, 0.13, 0.5, 0.1, 0.2])
    rows, answers = library(cal, 280, weights, float(cuts[0]))
    nonconformity = []
    for row, truth in zip(rows, answers, strict=True):
        indices, distance = neighbors(row, bank, scale)
        if distance <= 4.5:
            center, radius = offsets(targets[indices])
            nonconformity.append(float(np.max(abs(truth - center) / radius)))
    factor = calibrate(nonconformity)
    model = dict(
        version=VERSION,
        seed=seed,
        widths=list(WIDTHS),
        weights={k: v.tolist() for k, v in weights.items()},
        thresholds=cuts.tolist(),
        bank=bank.tolist(),
        errors=targets.tolist(),
        scale=scale.tolist(),
        factor=factor,
        training=dict(
            **history,
            quiet=100,
            reference=len(bank),
            calibration=len(nonconformity),
            target=TARGET,
            neighbors=NEIGHBORS,
        ),
    )
    return dict(model=model, checksum=fingerprint(model))


def restore(path: Path) -> Document:
    wrapper = fields(decode(read_input(path)), {"model", "checksum"})
    m = wrapper["model"]
    if (
        not isinstance(m, dict)
        or m.get("version") != VERSION
        or m.get("widths") != list(WIDTHS)
        or fingerprint(m) != wrapper["checksum"]
    ):
        raise CaseError("Event model version or checksum mismatch.")
    n = integer(m["training"]["reference"], "reference", 50, 720)
    expected = {
        "bank": (n, 7),
        "scale": (7,),
        "errors": (n, 3),
        "thresholds": (2,),
        "filters": (37, 16),
        "readout": (16,),
        "bias": (1,),
    }
    for name, shape in expected.items():
        a = np.asarray((m if name in m else m["weights"])[name], dtype=float)
        if a.shape != shape or not np.isfinite(a).all() or np.any(abs(a) > 1e6):
            raise CaseError("Invalid event model arrays.")
    if min(m["scale"]) <= 0 or not 0 < m["factor"] < 1e4:
        raise CaseError("Invalid calibration scale.")
    return wrapper


def estimate(c: Curve, fit: Document, m: Document) -> Document | None:
    """Retain dependence in the error draws. Calibrate a separate simultaneous region."""
    if fit["flags"]:
        return None
    ids, distance = neighbors(features(fit), np.array(m["bank"]), np.array(m["scale"]))
    if distance > 4.5:
        fit["flags"].append("No close simulation support")
        return None
    draws = np.array(m["errors"])[ids]
    mid, unit = offsets(draws)
    radius = unit * m["factor"]

    def inverse(z: Array) -> Array:
        return np.column_stack(
            (
                c.origin + (fit["hour"] + fit["hours"] * z[:, 0]) / 24,
                fit["hours"] * np.exp(z[:, 1]),
                1e6 * fit["depth"] * np.exp(z[:, 2]),
            )
        )

    interval = inverse(np.stack([mid - radius, mid, mid + radius])).T
    return dict(
        center=interval[0].tolist(),
        hours=interval[1].tolist(),
        depth_ppm=interval[2].tolist(),
        draws=inverse(draws).tolist(),
        distance=distance,
    )
