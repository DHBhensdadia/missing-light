"""Fold observed samples only. Keep aliases and repeated products in one role."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .evidence import CaseError, Document, decode, digest, fields, integer, read_input, text
from .job_plan import fingerprint
from .pixel_inputs import Array, bounded
from .reference import identifier, rows, star

FAMILIES = ("trend", "pointing", "events", "image")
NORMAL = (55, 105)
COARSE = (25, 55)


@dataclass
class Study:
    source: str
    key: str
    info: list[Document]
    exclusions: set[str]
    views: dict[str, list[Document]]
    seed: int
    capacity: int


def vector(values: object, size: int) -> Array:
    items = rows(values, "measurements")
    if len(items) != size or not all(type(v) in (int, float) for v in items):
        raise CaseError("Use aligned arrays of real measurements.")
    a = np.asarray(items, dtype=float)
    if not np.isfinite(a).all() or np.max(np.abs(a)) > 1e10:
        raise CaseError("Nonfinite or excessive measurements.")
    return a


def difference(value: object) -> list[float] | None:
    if value is None:
        return None
    pixels = rows(value, "difference image")
    side = len(pixels)
    if not 3 <= side <= 21 or side % 2 == 0:
        raise CaseError("Use an odd square difference stamp centred on the target.")
    image = np.stack([vector(row, side) for row in pixels])
    loss = np.maximum(image, 0)
    total = loss.sum()
    if total <= 0:
        return None
    y, x = np.indices(loss.shape) - side // 2
    frac = loss / total
    return [
        float(np.hypot((x * frac).sum(), (y * frac).sum())),
        float(frac.max()),
        float(np.sqrt(((x * x + y * y) * frac).sum())),
    ]


def bins(x: Array, flux: Array, count: int) -> Document:
    """Median relative flux per half-open bin of the normalized interval [0, 1)."""
    keep = (x >= 0) & (x < 1)
    j = np.minimum((x[keep] * count).astype(int), count - 1)
    sizes = np.bincount(j, minlength=count)
    order = np.lexsort((flux[keep], j))
    data = flux[keep][order]
    ends = sizes.cumsum()
    values: list[float | None] = []
    for stop, n in zip(ends, sizes, strict=True):
        values.append(
            float((data[stop - n // 2 - 1] + data[stop - (n + 1) // 2]) / 2) if n else None
        )
    return dict(values=values, counts=sizes.tolist())


def fold(
    time: Array,
    flux: Array,
    trend: Array | None,
    pointing: Array | None,
    meta: Document,
    image: list[float] | None,
    scenario: str,
) -> Document:
    period = meta["period"] * (1.01 if scenario == "drift" else 1)
    width = meta["hours"] / 24
    midpoint = (time[0] + time[-1]) / 2
    pivot = meta["epoch"] + np.rint((midpoint - meta["epoch"]) / meta["period"]) * meta["period"]
    cycles = np.floor((time - pivot) / period + 0.5)
    phase = (time - pivot) / period - cycles
    keep = ~((phase >= 0) & (phase < 0.20)) if scenario == "gap" else np.ones(len(flux), dtype=bool)
    local = phase * period / width
    inside = (abs(local) <= 0.5) & keep
    outside = (abs(local) >= 1) & (abs(local) < 2.5) & keep
    a, b = COARSE if scenario == "coarse" else NORMAL
    near = bins(local[keep] / 5 + 0.5, flux[keep], a)
    orbit = bins(phase[keep] + 0.5, flux[keep], b)

    def contrast(stream: Array | None) -> list[float] | None:
        if stream is None or not (inside.any() and outside.any()):
            return None
        outer = stream[outside]
        return [
            float(np.median(stream[inside]) - np.median(outer)),
            float(np.quantile(outer, 0.9) - np.quantile(outer, 0.1)),
        ]

    epochs, counts = np.unique(cycles[inside], return_counts=True)
    depths = []
    # Group via one sort rather than scanning all cadences for each epoch.
    f = flux[inside]
    order = np.lexsort((f, cycles[inside]))
    ordered = f[order]
    for stop, n in zip(counts.cumsum(), counts, strict=True):
        depths.append(float(1 - (ordered[stop - n // 2 - 1] + ordered[stop - (n + 1) // 2]) / 2))
    events = None
    if len(epochs) >= 2:
        even = np.array(depths)[epochs % 2 == 0]
        odd = np.array(depths)[epochs % 2 != 0]
        if len(even) and len(odd):
            events = [
                float(np.median(depths)),
                float(np.std(depths)),
                float(abs(np.median(even) - np.median(odd))),
            ]
    diagnostics = dict(
        trend=contrast(trend),
        pointing=contrast(pointing),
        events=events,
        image=image if scenario == "nominal" else None,
    )
    return dict(
        local=near,
        orbit=orbit,
        diagnostics=diagnostics,
        supported=bool(len(epochs) >= 2 and outside.sum() >= 3),
        events=len(epochs),
        inside=int(inside.sum()),
        observed=int(keep.sum()),
    )


def load(path: Path, *, training: bool) -> Study:
    raw = read_input(path)
    config = fields(
        decode(raw),
        {"source", "records", "seed", "capacity"} if training else {"source", "records"},
    )
    source = text(config["source"], "source")
    seed = integer(config.get("seed", 0), "seed", 0, 2**32 - 1)
    capacity = integer(config.get("capacity", 1), "capacity", 1, 512)
    entries = rows(config["records"], "records")
    if not 1 <= len(entries) <= 512:
        raise CaseError("Use 1 to 512 orbital observations per manifest.")
    info: list[Document] = []
    identities: dict[str, str] = {}
    labels: dict[str, tuple[object, ...]] = {}
    unique: set[str] = set()
    signatures = []
    size = 0
    views: dict[str, list[Document]] = {
        key: []
        for key in (("nominal", "coarse") if training else ("nominal", "coarse", "drift", "gap"))
    }
    for entry in entries:
        row = fields(
            entry,
            {
                "id",
                "target",
                "links",
                "group",
                "mission",
                "product",
                "cadence",
                "period",
                "epoch",
                "hours",
                "file",
                "role",
                "label",
            },
        )
        rid = text(row["id"], "observation ID", 80)
        target = star(row["target"])
        group = text(row["group"], "system group", 96).strip().casefold()
        product = text(row["product"], "product", 64)
        cadence = bounded(row["cadence"], "cadence seconds", 0.1, 86400)
        role, mission, label = row["role"], row["mission"], row["label"]
        if mission not in ("Kepler", "TESS") or role not in (
            ("source", "target", "unlabelled") if training else ("test",)
        ):
            raise CaseError("Use distinct development and test manifests.")
        if (role == "source" and mission != "Kepler") or (role == "target" and mission != "TESS"):
            raise CaseError("Source must be Kepler and adaptation must be TESS.")
        if (
            (role == "unlabelled" and label is not None)
            or (label is None and role in ("source", "target"))
            or (label is not None and (type(label) is not int or label not in (0, 1)))
        ):
            raise CaseError("Use 0 or 1 for training and null for unlabelled stars.")
        if labels.setdefault(group, (role, mission, label)) != (role, mission, label):
            raise CaseError("Related systems have inconsistent roles, mission or labels.")
        duration = bounded(row["hours"], "duration hours", 0.001, 1e4)
        period = bounded(row["period"], "period days", 0.01, 1e5)
        if duration * 5 > period * 24:
            raise CaseError("Five durations must fit within one orbit.")
        meta = dict(
            id=rid,
            target=target,
            group=group,
            role=role,
            mission=mission,
            product=product,
            cadence=cadence,
            label=label,
            period=period,
            epoch=bounded(row["epoch"], "epoch", -1e7, 1e7),
            hours=duration,
        )
        name = identifier(row["file"])
        file = path.parent / name
        if file.is_symlink() or not name.endswith(".json"):
            raise CaseError("Use sibling JSON measurements.")
        blob = read_input(file)
        size += len(blob)
        if size > 256 * 1024**2:
            raise CaseError("Reduce the manifest to at most 256 MiB of measurements.")
        signatures.append(digest(blob))
        data = fields(decode(blob), {"time", "flux", "trend", "pointing", "image"})
        n = len(rows(data["time"], "times"))
        if not 10 <= n <= 50000:
            raise CaseError("Use 10 to 50000 observed samples.")
        t, flux = vector(data["time"], n), vector(data["flux"], n)
        if (
            np.any(np.diff(t) <= 0)
            or abs(t - meta["epoch"]).max() > 1e6
            or not 0.5 < np.median(flux) < 1.5
        ):
            raise CaseError("Use increasing times and normalized relative flux near unity.")
        links = [star(v) for v in rows(row["links"], "linked stars")]
        if len(links) > 64:
            raise CaseError("Too many linked targets. Supply a common group.")
        for token in ["group/" + group, *("star/" + v.casefold() for v in [target, *links])]:
            if identities.setdefault(token, group) != group:
                raise CaseError("Linked stars must remain in one group.")
        for token in (
            "id/" + rid.strip().casefold(),
            "samples/" + fingerprint([t.tolist(), flux.tolist()]),
        ):
            if token in unique:
                raise CaseError("Duplicate observation or measurement series.")
            unique.add(token)
        trend = None if data["trend"] is None else vector(data["trend"], n)
        pointing = None if data["pointing"] is None else vector(data["pointing"], n)
        image = difference(data["image"])
        for key, collection in views.items():
            collection.append(fold(t, flux, trend, pointing, meta, image, key))
        info.append(meta)
    exclusions = {fingerprint(token) for token in unique.union(identities)}
    return Study(
        source, fingerprint([digest(raw), signatures]), info, exclusions, views, seed, capacity
    )
