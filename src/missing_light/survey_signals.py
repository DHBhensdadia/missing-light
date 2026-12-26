"""One declared periodic signal per system. Keep screening independent of adjudication."""

from pathlib import Path

import numpy as np

from .evidence import CaseError, Document, decode, digest, fields, integer, read_input, text
from .pixel_inputs import Array, bounded
from .reference import day, identifier, rows, star
from .replay_inputs import measurement
from .transit_kernel import shape

BINS = np.arange(-15, 16)
GRID = BINS / 10.0
ROW = {
    "id",
    "target",
    "sector",
    "product",
    "detector",
    "tick",
    "flux",
    "catalogue",
    "review",
    "truth",
    "probability",
    "control",
}
METHODS = ("central", "flexible")


def release(path: Path) -> Document:
    raw = read_input(path)
    d = fields(
        decode(raw), {"name", "date", "kind", "population", "method", "threshold", "records"}
    )
    date = day(d["date"])
    text(d["name"], "release", 80)
    text(d["population"], "sampling frame", 240)
    if d["kind"] not in ("simulation", "proxy", "independent", "unlabelled"):
        raise CaseError("Declare a simulation, proxy, independent or unlabelled population.")
    if d["method"] not in METHODS:
        raise CaseError("Use central or flexible transit templates.")
    d["threshold"] = bounded(d["threshold"], "deep threshold", 0.01, 1e5)
    records = rows(d["records"], "survey records")
    if not 1 <= len(records) <= 2500:
        raise CaseError("Use one to 2500 distinct systems per release.")
    seen: set[str] = set()
    for item in records:
        r = fields(item, ROW)
        code = identifier(r["id"]).casefold()
        r["target"] = star(r["target"])
        for name in ("sector", "product", "detector"):
            text(r[name], name, 64)
        if r["tick"] is not None:
            integer(r["tick"], "spacecraft cadence index", 0, 10**12)
        flux = measurement("flux", r["flux"], date)
        keys = {
            "id/" + code,
            "target/" + r["target"].casefold(),
            *("root/" + root for root in flux["roots"]),
        }
        if seen.intersection(keys):
            raise CaseError("Use one signal per independent system with distinct acquisitions.")
        seen.update(keys)
        cat = fields(r["catalogue"], {"host", "radius_solar", "fraction"})
        cat["host"] = star(cat["host"])
        if cat["radius_solar"] is not None:
            cat["radius_solar"] = bounded(cat["radius_solar"], "stellar radius", 0.001, 1e4)
        if cat["fraction"] is not None:
            cat["fraction"] = bounded(cat["fraction"], "host light fraction", 1e-6, 1)
        if r["review"] not in ("unreviewed", "hold", "accept", "dismiss"):
            raise CaseError("Specify an existing review or unreviewed.")
        if r["truth"] not in ("positive", "negative", None) or (
            d["kind"] == "unlabelled" and r["truth"] is not None
        ):
            raise CaseError("Check the outcome and sampling frame.")
        if r["probability"] is not None:
            r["probability"] = bounded(r["probability"], "external probability", 0, 1)
        if type(r["control"]) is not bool:
            raise CaseError("Declare control membership explicitly.")
    d["records"] = sorted(records, key=lambda r: r["id"])
    d["sha256"] = digest(raw)
    return d


def screen(f: Document) -> float | None:
    """Fixed core versus flanks in units of the supplied bin noise."""
    y = np.asarray(f["loss_ppm"], dtype=float)
    valid = np.isfinite(y)
    groups = [y[valid & z] for z in (BINS < -7, abs(BINS) <= 3, BINS > 7)]
    if min(map(len, groups)) < 3 or f["cadence"] > f["hours"] * 3600:
        return None
    a, b, c = groups
    noise = f["noise_ppm"] * np.sqrt(0.25 / len(a) + 1 / len(b) + 0.25 / len(c))
    return float((b.mean() - (a.mean() + c.mean()) / 2) / noise)


def fit(f: Document, method: str) -> Document:
    """Profile an affine baseline for every chord, time offset and duration."""
    y = np.asarray(f["loss_ppm"], dtype=float)
    ok = np.isfinite(y)
    t = GRID[ok]
    y = y[ok]
    exposure = f["cadence"] / 3600 / f["hours"]
    trials = [
        (k, w, dt)
        for k in (("central",) if method == "central" else ("central", "limb"))
        for w in (0.75, 1.0, 1.25)
        for dt in (-0.2, -0.1, 0.0, 0.1, 0.2)
    ]
    models = np.stack([shape(k, t - dt, w, exposure) for k, w, dt in trials])
    q, _ = np.linalg.qr(np.column_stack((np.ones(len(y)), t)))
    residual = y - q @ (q.T @ y)
    basis = models - (models @ q) @ q.T
    norm = np.linalg.norm(basis, axis=1)
    amp = np.maximum(basis @ residual, 0) / np.maximum(norm, 1e-12)
    best = int(np.argmax(amp))
    depth = float(amp[best] / max(norm[best], 1e-12))
    rms = float(np.linalg.norm(residual - depth * basis[best]) / np.sqrt(len(y) - 3))
    noise = max(f["noise_ppm"], rms)
    kind, width, offset = trials[best]
    return dict(
        score=float(amp[best] / noise),
        kind=kind,
        depth_ppm=depth,
        error_ppm=float(noise / max(norm[best], 1e-12)),
        rms_ppm=rms,
        hours=width * f["hours"],
        offset_hours=offset * f["hours"],
        templates=len(trials),
    )


def coordinates(f: Document) -> tuple[Array, Array] | None:
    y = np.asarray(f["loss_ppm"], dtype=float)
    mask = np.isfinite(y)
    outer = mask & (abs(BINS) > 7)
    if mask.sum() < 18 or outer.sum() < 5:
        return None
    # Only adjacent samples contribute to roughness. Never connect gaps.
    z = (y - np.median(y[outer])) / f["noise_ppm"]
    finite = z[mask]
    scale = max(float(np.max(abs(finite))), 1.0)
    unit = finite / scale
    dif = np.diff(z)
    slopes = dif[np.isfinite(dif)] / scale
    extremum = int(np.nanargmax(abs(z)))
    values = np.array(
        [
            np.log1p(scale),
            unit.min(),
            unit.max(),
            np.mean(unit),
            np.std(unit),
            np.mean(abs(slopes)),
            np.max(abs(slopes)),
            GRID[extremum],
            np.mean(unit**3),
            np.mean(abs(unit) > 0.5),
        ]
    )
    return values, z


def correlated(a: Array, b: Array) -> bool:
    ok = np.isfinite(a) & np.isfinite(b)
    if ok.sum() < 15:
        return False
    x, y = a[ok], b[ok]
    return bool(x @ y >= 0.9 * max(1.0, float(np.linalg.norm(x) * np.linalg.norm(y))))


def unusual(records: list[Document]) -> Document:
    """Seek synchronized shape families first, then rank remaining anomalies."""
    data = []
    for r in records:
        r["novelty"] = None
        v = coordinates(r["flux"])
        if v is not None:
            data.append((r, *v))
    clusters = []
    flagged: set[int] = set()
    buckets: dict[tuple[str, str, float, int], list[int]] = {}
    for i, (r, _, z) in enumerate(data):
        if r["tick"] is None or np.nanmax(abs(z)) < 5:
            continue
        key = (r["sector"], r["detector"], r["flux"]["cadence"], r["tick"])
        buckets.setdefault(key, []).append(i)
    for indices in buckets.values():
        for i in indices:
            if i in flagged:
                continue
            aligned = [
                j for j in indices if j not in flagged and correlated(data[i][2], data[j][2])
            ]
            if len({data[j][0]["catalogue"]["host"].casefold() for j in aligned}) >= 3:
                anchor = data[i][0]
                group = dict(
                    sector=anchor["sector"],
                    detector=anchor["detector"],
                    tick=anchor["tick"],
                    anchor=anchor["id"],
                    ids=[data[j][0]["id"] for j in aligned],
                )
                clusters.append(group)
                for j in aligned:
                    data[j][0]["novelty"] = dict(status="synchronous", anchor=anchor["id"])
                flagged.update(aligned)
    # Similar shapes at other cadences remain inspectable outside the warning group.
    signatures = {
        r["id"]: z for r, _, z in data if r["novelty"] and r["novelty"]["anchor"] == r["id"]
    }
    pool = [(r, v, z) for i, (r, v, z) in enumerate(data) if i not in flagged]
    ranked = []
    if len(pool) >= 6:
        features = np.stack([v for _, v, _ in pool])
        scale = np.maximum(0.08, np.subtract(*np.percentile(features, [75, 25], axis=0)) / 1.349)
        for i, (r, _, z) in enumerate(pool):
            dist = np.linalg.norm((features - features[i]) / scale, axis=1)
            dist[i] = np.inf
            near = np.argsort(dist, kind="stable")[:5]
            r["novelty"] = dict(
                status="ranked",
                similar_group=next((k for k, s in signatures.items() if correlated(z, s)), None),
                distance=float(dist[near[-1]]),
                neighbors=[pool[j][0]["id"] for j in near],
                clock=r["tick"] is not None,
            )
        ranked = [r["id"] for r, _, _ in sorted(pool, key=lambda v: -v[0]["novelty"]["distance"])]
    return dict(
        clusters=clusters,
        ranked=ranked,
        insufficient=len(records) - len(data),
        unchecked=sum(r["tick"] is None for r in records),
    )
