"""Exposure-aware tests at a declared time and exploratory archival searches."""

from decimal import Decimal
from math import erfc, sqrt
from pathlib import Path
from statistics import NormalDist

import numpy as np

from .activity import Vector
from .evidence import CaseError, Document, Observation, fields, integer, read_input, text
from .night_clock import bounded, epoch, items
from .night_precision import integrated

# Equal-probability integration of a Gaussian prediction in time.
OFFSETS = np.array([NormalDist().inv_cdf((i + 0.5) / 81) for i in range(81)])
CUT = 3.0
DETECTION = 0.9


def tail(z: float) -> float:
    return 0.5 * erfc(z / sqrt(2))


def window(value: object, names: list[str]) -> Document:
    w = fields(
        value,
        {
            "bjd_tdb",
            "duration_min",
            "ramp",
            "exposure_s",
            "white_ppm",
            "red_ppm",
            "decay_min",
            "exception",
            "band",
            "aperture",
            "signals",
        },
    )
    epoch(w["bjd_tdb"])
    text(w["band"], "passband", 48)
    text(w["aperture"], "aperture", 120)
    for key, low, high in [
        ("duration_min", 1, 720),
        ("ramp", 0, 0.5),
        ("exposure_s", 0.1, 3600),
        ("white_ppm", 0.01, 1e6),
        ("red_ppm", 0, 1e6),
        ("decay_min", 0.01, 10000),
        ("exception", 0.0001, 0.4),
    ]:
        bounded(w[key], key, low, high)
    for signal in fields(w["signals"], set(names)).values():
        fields(signal, {"depth_ppm", "share", "offset_min", "sigma_min", "duration_min"})
        bounded(signal["depth_ppm"], "intrinsic loss", 0, 1e6)
        bounded(signal["share"], "aperture fraction", 0, 1)
        bounded(signal["offset_min"], "timing difference", -1e6, 1e6)
        bounded(signal["sigma_min"], "timing uncertainty", 0, 1e5)
        bounded(signal["duration_min"], "duration", 1, 720)
    # JSON object order may change when a frozen forecast is serialized.
    return dict(w, signals={name: w["signals"][name] for name in names})


def schedule(w: Document, cadence: object, availability: object) -> Vector:
    step = bounded(cadence, "cadence", w["exposure_s"], 7200) / 60
    half = w["exposure_s"] / 120
    spans = []
    last = -1e6
    for span in items(availability, "planned intervals", 0, 64):
        a, b = [bounded(x, "minute limit", -1440, 1440) for x in items(span, "interval", 2, 2)]
        if a < last or b <= a:
            raise CaseError("Use increasing disjoint visit intervals.")
        last = b
        if (b - a) / step > 3001:
            raise CaseError("Reduce the cadence count for one visit.")
        spans.extend(np.arange(a + half, b - half + 1e-9, step).tolist())
    if len(spans) > 3000:
        raise CaseError("Select up to 3000 integrations.")
    return np.asarray(spans, dtype=float)


def extract(path: Path, selection: object, w: Document, kind: str) -> Document:
    req = fields(selection, {"table", "mask", "limits_min"})
    lo, hi = [
        bounded(v, "selection", -1440, 1440) for v in items(req["limits_min"], "limits", 2, 2)
    ]
    if hi <= lo:
        raise CaseError("Select a positive interval.")
    obs = Observation.parse(read_input(path.parent / text(req["table"], "table path", 2048)))
    meta = obs.metadata
    if meta["target"] != w["aperture"]:
        raise CaseError("The prepared table and requested aperture do not match.")
    if kind == "observation" and meta["product"].lower() in ("synthetic", "simulation"):
        raise CaseError("Keep synthetic visits separate from observations.")
    mask = {integer(v, "cadence") for v in items(req["mask"], "mask", 0, 40000)}
    if mask - obs.samples.keys():
        raise CaseError("Mask refers to an unknown cadence.")
    delta = Decimal(meta["reference_jd"]) - Decimal(w["bjd_tdb"])
    rows = []
    excluded = untimed = 0
    for r in obs.samples.values():
        if r.time is None:
            untimed += 1
            continue
        t = float((delta + Decimal(r.time)) * 1440)
        if lo <= t <= hi:
            if r.quality or r.flux is None or r.cadence in mask:
                excluded += 1
            else:
                rows.append((t, str(r.cadence), r.flux))
    rows.sort()
    if len(rows) > 3000:
        raise CaseError("Select at most 3000 integrations per prediction.")
    if len(rows) > 1 and np.min(np.diff([r[0] for r in rows])) < w["exposure_s"] / 60 * 0.999:
        raise CaseError("Overlapping or duplicated exposure times.")
    # Normalize once for the entire window so local slopes remain measurable.
    level = float(np.median([r[2] for r in rows])) if rows else 1.0
    if level <= 0:
        raise CaseError("Use positive baseline photometry.")
    return dict(
        table_sha256=obs.fingerprint,
        upstream=meta["source_sha256"],
        observation=meta["observation"],
        unit=meta["flux_unit"],
        level=level,
        excluded=excluded,
        untimed=untimed,
        mask=sorted(mask),
        limits_min=[lo, hi],
        times=[r[0] for r in rows],
        cadences=[r[1] for r in rows],
        ppm=[(r[2] / level - 1) * 1e6 for r in rows],
    )


def whiten(t: Vector, x: Vector, w: Document) -> Vector:
    """Innovations for exponential covariance plus independent measurement errors."""
    white = w["white_ppm"] ** 2
    red = w["red_ppm"] ** 2
    if not red:
        return x / sqrt(white)
    trans = np.exp(-np.diff(t) / w["decay_min"])
    variance = red
    state = np.zeros(x.shape[1])
    out = np.empty_like(x)
    for i, row in enumerate(x):
        if i:
            rho = trans[i - 1]
            state *= rho
            variance = variance * rho**2 + red * (1 - rho**2)
        residual = row - state
        out[i] = residual / np.sqrt(variance + white)
        state += variance / (variance + white) * residual
        variance *= white / (variance + white)
    return out


def profiles(w: Document, t: Vector, centre: Vector, duration: float) -> Vector:
    return integrated(t[:, None] - centre[None, :], w["exposure_s"] / 60, duration, w["ramp"])


def detector(
    w: Document, t: Vector, ppm: Vector | None = None, shifts: Vector | None = None
) -> Document:
    """Project out level and slope once. Do not optimize the prospective detector."""
    duration = w["duration_min"]
    h = w["exposure_s"] / 120

    def support(shift: float) -> list[int]:
        u = t - shift
        return [
            int(np.sum(u + h <= -duration / 2)),
            int(np.sum(abs(u) + h <= duration / 2)),
            int(np.sum(u - h >= duration / 2)),
        ]

    count = support(0)
    result: Document = dict(
        frames=len(t),
        counts=count,
        error_ppm=None,
        depth_ppm=None,
        z=None,
        scan=[],
        limits=[],
        usable=False,
    )
    if len(t) < 9:
        return result
    centres = np.array([0.0]) if shifts is None else shifts.copy()
    centres[len(centres) // 2] = 0.0
    shape = profiles(w, t, centres, duration)
    order = list(w["signals"])
    signals = []
    for name in order:
        s = w["signals"][name]
        signals.append(
            profiles(w, t, s["offset_min"] + s["sigma_min"] * OFFSETS, s["duration_min"])
        )
    values = np.zeros(len(t)) if ppm is None else ppm
    full = np.column_stack(
        [np.ones(len(t)), (t - t.mean()) / np.ptp(t), values, -shape, *[-v for v in signals]]
    )
    out = whiten(t, full, w)
    base = np.linalg.qr(out[:, :2])[0]
    proj = out[:, 2:] - base @ (base.T @ out[:, 2:])
    for i, shift in enumerate(centres):
        col = proj[:, 1 + i]
        norm = float(np.linalg.norm(col))
        counts = support(float(shift))
        if min(counts) < 3 or norm < 1e-12:
            continue
        row: Document = dict(shift_min=float(shift), counts=counts, error_ppm=1 / norm)
        if ppm is not None:
            z = float(col @ proj[:, 0]) / norm
            row.update(depth_ppm=z / norm, z=z)
        if shifts is not None:
            result["scan"].append(row)
        if shift != 0:
            continue
        result.update(row, usable=True)
        for name, signal in zip(
            order, np.split(proj[:, 1 + len(centres) :], len(order), axis=1), strict=True
        ):
            s = w["signals"][name]
            loss = s["depth_ppm"] * s["share"]
            response = (col @ signal) / norm**2
            expected = loss * response
            fault = w["exception"]
            power = probability(expected, 1 / norm, fault)
            ideal = (
                loss / (CUT + NormalDist().inv_cdf((DETECTION - 0.5 * fault) / (1 - fault)))
                if fault < 0.2
                else None
            )
            result["limits"].append(
                dict(
                    name=name,
                    loss_ppm=loss,
                    power=power,
                    faint=probability(expected, 2 / norm, fault),
                    required_ppm=ideal or None,
                    matched_ppm=required(expected, loss, fault),
                    response=float(np.mean(response)),
                )
            )
    return result


def probability(expected: Vector, error: float, fault: float) -> float:
    # A declared fraction of results is unrelated to the model, split evenly.
    return 0.5 * fault + (1 - fault) * sum(tail(CUT - x / error) for x in expected) / len(expected)


def required(expected: Vector, loss: float, fault: float) -> float | None:
    """Largest conditional depth error giving 90% recovery at this actual sampling."""
    if not loss or fault >= 0.2 or probability(expected, 1e-6, fault) < DETECTION:
        return None
    lo, hi = 0.0, max(loss, float(expected.max()))
    for _ in range(34):
        mid = (lo + hi) / 2
        if probability(expected, mid, fault) >= DETECTION:
            lo = mid
        else:
            hi = mid
    return lo


def archive(plan: Document, path: Path) -> list[Document]:
    results: list[Document] = []
    seen = set()
    trials = 0
    for row in items(plan["searches"], "historical searches", 1, 24):
        entry = fields(row, {"id", "window", "range_min", "steps", "selection"})
        name = text(entry["id"], "search", 80)
        if name in seen:
            raise CaseError("Use distinct search identifiers.")
        seen.add(name)
        w = window(entry["window"], plan["names"])
        radius = bounded(entry["range_min"], "search radius", 0, 720)
        n = integer(entry["steps"], "steps per side", 0, 32)
        if (radius == 0) != (n == 0):
            raise CaseError("Use zero steps only for a fixed centre.")
        data = extract(path, entry["selection"], w, plan["kind"])
        test = detector(
            w,
            np.array(data["times"]),
            np.array(data["ppm"]),
            np.linspace(-radius, radius, 2 * n + 1),
        )
        trials += 2 * n + 1
        best = max(test["scan"], key=lambda v: v["z"], default=None)
        results.append(dict(id=name, window=w, data=data, test=test, best=best))
    for result in results:
        best = result["best"]
        bound = min(1.0, trials * tail(best["z"])) if best else None
        result.update(
            trials=trials,
            bound=bound,
            status="Insufficient coverage"
            if bound is None
            else "Candidate dip"
            if bound <= 0.01
            else "No significant dip",
        )
    return results
