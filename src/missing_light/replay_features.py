"""Comparable transit summaries, observation support and correlated pixel offsets."""

import numpy as np

from .evidence import Document
from .pixel_inputs import Array
from .replay_inputs import LABELS
from .transit_kernel import shape

MORPH = ("period_days", "hours", "depth_ppm", "wing_fraction", "asymmetry", "disk_error")
CONTEXT = ("magnitude", "cadence", "noise_ppm", "contamination")
NAMES = MORPH + CONTEXT
FLOORS = np.array([0.15, 0.1, 0.15, 0.05, 0.05, 0.05, 0.4, 0.1, 0.15, 0.04])


def pixel_path(p: Document) -> list[Document]:
    """Vary one coordinate and follow the conditional mean of the other."""
    x, y, sx, sy, r = (p[k] for k in ("x", "y", "sx", "sy", "rho"))
    cov = np.array([[sx * sx, sx * sy * r], [sx * sy * r, sy * sy]])
    chol = np.linalg.cholesky(cov)
    readings = []
    for j in range(2):
        for level in (-2, -1, 0, 1, 2):
            if level == 0 and j:
                continue
            delta = cov[:, j] / np.sqrt(cov[j, j]) * level
            point = np.array([x, y]) + delta
            significance = float(np.linalg.norm(np.linalg.solve(chol, point)))
            readings.append(
                dict(
                    axis="xy"[j],
                    level=level,
                    x=float(point[0]),
                    y=float(point[1]),
                    distance=float(np.linalg.norm(np.linalg.solve(chol, delta))),
                    offset=significance,
                )
            )
    return readings


def extract(row: Document, *, legacy: bool = False) -> Document | None:
    f = row["flux"]
    t = np.linspace(-1.5, 1.5, 31)
    y = np.asarray(f["loss_ppm"], dtype=float)
    mask = np.isfinite(y)
    core = abs(t) < 0.31
    if (
        min(
            *(int((mask & a).sum()) for a in (core, t < -0.65, t > 0.65)),
            int((mask & (abs(t) <= 0.5)).sum()) // 2,
        )
        < 3
    ):
        return None
    z = t[mask]
    y = y[mask]
    noise = f["noise_ppm"]
    exposure = f["cadence"] / 3600 / f["hours"]
    if exposure > 1:
        return None
    baseline = np.column_stack((np.ones(len(z)), z))

    def fit(kind: str, w: float) -> Document:
        if kind == "box":
            profile = np.clip(
                (np.minimum(z + exposure / 2, w / 2) - np.maximum(z - exposure / 2, -w / 2))
                / exposure,
                0,
                1,
            )
        else:
            profile = shape(kind, z, w, exposure)
        a = np.column_stack((baseline, profile))
        beta = np.linalg.lstsq(a, y, rcond=None)[0]
        residual = (y - a @ beta) / noise
        clean = profile - baseline @ np.linalg.lstsq(baseline, profile, rcond=None)[0]
        uncertainty = noise / max(float(np.linalg.norm(clean)), 1e-6)
        return dict(
            kind=kind,
            stretch=w,
            depth_ppm=float(beta[2]),
            error_ppm=uncertainty,
            residual=float(np.mean(residual**2)),
            snr=float(beta[2] / uncertainty),
        )

    box = fit("box", 1.0)
    disk = min(
        (fit(k, w) for k in ("central", "limb") for w in (0.8, 1.0, 1.2)),
        key=lambda x: x["residual"],
    )
    # Version one used a floating boundary which can include only the right edge.
    outer = abs(z) > 0.7 if legacy else abs(np.arange(-15, 16)[mask]) > 7
    level = float(np.median(y[outer]))
    depth = float(np.median(y[abs(z) < 0.31]) - level)
    if depth <= 0 or box["snr"] <= 0 or disk["snr"] <= 0:
        return None
    scale = max(depth, noise)
    symmetric = mask & mask[::-1] & (abs(t) < 0.61)
    measured = np.array(f["loss_ppm"], dtype=float)
    if symmetric.sum() < 5:
        return None
    asym = float(np.median(abs(measured[symmetric] - measured[::-1][symmetric])) / scale)
    wing = (abs(z) > 0.3 + 1e-6) & (abs(z) < 0.61)
    if not wing.any():
        return None
    summary = dict(
        period_days=f["period_days"],
        hours=f["hours"],
        depth_ppm=depth,
        wing_fraction=float((np.mean(y[wing]) - level) / scale),
        asymmetry=asym,
        disk_error=float(np.sqrt(disk["residual"]) * noise / scale),
        **{k: f[k] for k in CONTEXT},
    )
    return dict(box=box, disk=disk, summary=summary)


def features(d: Document) -> Array:
    x = d["summary"]
    return np.array(
        [
            np.log(x[k])
            if k in ("period_days", "hours", "depth_ppm", "cadence", "noise_ppm")
            else x[k]
            for k in NAMES
        ]
    )


def domain(r: Document) -> Document:
    f = r["flux"]
    return dict(
        sector=r["sector"],
        detector=r["detector"],
        product=r["product"],
        stellar=r["stellar"],
        year=f["observed"][:4],
        cadence=f"{f['cadence']:g} s",
        magnitude="faint" if f["magnitude"] >= 12 else "bright",
        crowding="crowded" if f["contamination"] >= 0.2 else "isolated",
    )


class Archive:
    def __init__(self, training: list[Document], references: list[Document]):
        self.rows = references
        values = np.stack([features(r["fit"]) for r in training])
        self.scale = np.maximum(
            FLOORS, np.subtract(*np.percentile(values, [75, 25], axis=0)) / 1.349
        )
        self.archive = np.stack([features(r["fit"]) for r in references])
        self.training = values
        # Each training row is its own nearest neighbour. Skip it when setting the cut.
        held = [float(np.partition(self.distances(v), 5)[5]) for v in values]
        self.cut = float(np.quantile(held, 0.95, method="higher"))

    def distances(self, v: Array) -> Array:
        return np.asarray(np.linalg.norm((self.training - v) / self.scale, axis=1), dtype=float)

    def compare(self, fit: Document) -> Document:
        v = features(fit)
        delta = ((self.archive - v) / self.scale)[:, : len(MORPH)]
        distances = np.linalg.norm(delta, axis=1)
        closest: Document = {}
        for i in np.argsort(distances, kind="stable"):
            r = self.rows[i]
            outcome = r["label"]["value"]
            if outcome in closest:
                continue
            closest[outcome] = dict(
                id=r["id"],
                target=r["target"],
                available=r["label"]["available"],
                distance=float(distances[i]),
                values={k: r["fit"]["summary"][k] for k in MORPH},
                differences={k: float(delta[i, j]) for j, k in enumerate(MORPH)},
            )
            if len(closest) == len(LABELS):
                break
        support = self.distances(v)
        fifth = float(np.partition(support, 4)[4])
        near = self.training[np.argsort(support, kind="stable")[:5]]
        contributions = np.mean(((near - v) / self.scale) ** 2, axis=0)
        return dict(
            distance=fifth,
            abstain=fifth > self.cut,
            neighbors=closest,
            contributions=dict(zip(NAMES, contributions.tolist(), strict=True)),
        )
