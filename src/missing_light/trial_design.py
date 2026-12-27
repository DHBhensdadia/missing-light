"""Keep trial truth out of the method directory and bind results to one frozen design."""

import math
import platform
import re
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from random import Random
from statistics import median

from .evidence import (
    CaseError,
    Document,
    Observation,
    decode,
    digest,
    encode,
    fields,
    integer,
    number,
    read_input,
)
from .job_plan import fingerprint, write_new
from .reference import identifier, rows, star
from .storage import check_directory
from .trial_models import ARMS, Orbit, control_test, nulls, templates

VERSION = "paired-photometry/1"
RANGES = {
    "period": (0.1, 100.0),
    "phase": (0.0, 1.0),
    "radius": (0.001, 0.2),
    "impact": (0.0, 1.0),
    "density": (0.05, 50.0),
    "fraction": (0.001, 1.0),
}


def settings(value: object) -> Document:
    data = fields(value, {"periods", "hours", "threshold", "capacity"})
    periods = [number(v, "period") for v in rows(data["periods"], "periods")]
    hours = number(data["hours"], "duration")
    if (
        not 1 <= len(periods) <= 4096
        or sorted(set(periods)) != periods
        or not 0.1 <= periods[0] <= periods[-1] <= 100
        or not 0.12 <= hours < 12 * periods[0]
        or periods[-1] * 24 / hours > 5000
    ):
        raise CaseError("Use a sorted unique grid and a compatible search duration.")
    integer(data["capacity"], "review capacity", 1, 10000)
    if not 0 < number(data["threshold"], "threshold") <= 1e6:
        raise CaseError("Use a positive score threshold up to one million.")
    return data


def _draw(rng: Random, ranges: object) -> Orbit:
    spec = fields(ranges, set(RANGES))
    values = {}
    for k, (lower, upper) in RANGES.items():
        pair = rows(spec[k], k)
        if len(pair) != 2:
            raise CaseError(f"Use two bounds for {k}.")
        lo, hi = (number(v, k) for v in pair)
        if not lower <= lo <= hi <= upper:
            raise CaseError(f"Invalid {k} range.")
        values[k] = rng.uniform(lo, hi)
    values["epoch"] = values.pop("phase") * values["period"]
    return Orbit(**values)


def _series(obs: Observation) -> tuple[list[float], list[float], Document]:
    points = sorted(
        (Decimal(s.time), s.flux)
        for s in obs.samples.values()
        if s.time is not None and s.flux is not None and not s.quality
    )
    if len(points) < 16:
        raise CaseError("Require at least 16 usable measurements.")
    origin = points[0][0]
    times = [float(t - origin) for t, _ in points]
    flux = [y for _, y in points]
    center = median(flux)
    if not math.isfinite(center) or center <= 0 or max(map(abs, flux)) / center > 1e6:
        raise CaseError("Check flux normalization and units.")
    if times[-1] > 10000 or len(set(times)) != len(points):
        raise CaseError("Use distinct measurement times over at most 10,000 days.")
    return (
        times,
        [y / center for y in flux],
        dict(
            origin=str(origin),
            baseline=center,
            reference_jd=obs.metadata["reference_jd"],
            column=obs.metadata["flux_column"],
            excluded=len(obs.samples) - len(flux),
            used=len(flux),
        ),
    )


def build(path: Path, directory: Path) -> Document:
    raw = read_input(path)
    spec = fields(decode(raw), {"seed", "search", "block", "sources"})
    seed = integer(spec["seed"], "seed")
    grid = settings(spec["search"])
    block = integer(spec["block"], "block length", 2, 40000)
    sources = rows(spec["sources"], "sources")
    if not 1 <= len(sources) <= 128:
        raise CaseError("Supply 1 to 128 source tables.")
    directory.mkdir(mode=0o700)
    public = directory / "curves"
    public.mkdir(mode=0o700)
    truth = []
    inventory: Document = {}
    targets: set[str] = set()
    seen: set[str] = set()
    upstream: set[str] = set()
    inputs = []
    for entry in sources:
        src = fields(entry, {"table", "stage", "group", "exposure_s", "draw"})
        if not isinstance(src["table"], str) or src["stage"] not in (
            "sap",
            "corrected",
            "simulated",
            "personal",
        ):
            raise CaseError("Supply a prepared table and its processing stage.")
        group = identifier(src["group"])
        obs = Observation.parse(read_input(path.parent / src["table"]))
        target = star(obs.metadata["target"])
        times, flux, meta = _series(obs)
        key = fingerprint([times, flux])
        parent = obs.metadata["source_sha256"]
        if target in targets or key in seen or (parent and parent in upstream):
            raise CaseError("Repeated source, host or normalized series. Use distinct inputs.")
        targets.add(target)
        seen.add(key)
        if parent:
            upstream.add(parent)
        if (src["stage"] == "sap" and meta["column"] != "SAP_FLUX") or (
            src["stage"] == "corrected" and meta["column"] == "SAP_FLUX"
        ):
            raise CaseError("Processing stage conflicts with the input column.")
        seconds = number(src["exposure_s"], "exposure")
        if not 0 < seconds <= 3600:
            raise CaseError("Supply exposure in seconds up to 3600.")
        local = fingerprint([seed, obs.fingerprint])
        orbit = _draw(Random(local), src["draw"])
        shapes, support = templates(times, orbit, seconds / 86400)
        arms, diagnostic = nulls(times, flux, block, Random(local + "null"))
        assigned = {}
        order = list(ARMS)
        Random(local + "order").shuffle(order)
        for name in order:
            if name in arms:
                y = arms[name]
            else:
                y = [v - loss for v, loss in zip(flux, shapes[name], strict=True)]
            token = fingerprint([local, name])[:24]
            assigned[name] = token
            content = encode(dict(time=times, flux=y)).encode()
            write_new(public / f"{token}.json", content)
            inventory[token] = digest(content)
        control = control_test(times, flux, orbit, grid["threshold"])
        truth.append(
            dict(
                target=target,
                group=group,
                source=obs.fingerprint,
                stage=src["stage"],
                exposure_s=seconds,
                draw=src["draw"],
                metadata=meta,
                orbit=asdict(orbit),
                support=support,
                nulls=diagnostic,
                arms=assigned,
                control=control,
            )
        )
        inputs.append(obs.fingerprint)
    private = dict(
        version=VERSION,
        seed=seed,
        block=block,
        python=platform.python_version(),
        specification=digest(raw),
        sources=inputs,
        targets=truth,
    )
    manifest = dict(version=VERSION, search=grid, curves=inventory, commitment=fingerprint(private))
    study = fingerprint(manifest)
    write_new(directory / "truth.json", encode(private).encode())
    write_new(public / "manifest.json", encode(manifest).encode())
    return dict(
        study=study,
        targets=len(truth),
        curves=len(inventory),
        supported=sum(t["support"]["eligible"] for t in truth),
    )


def manifest_at(directory: Path) -> Document:
    check_directory(directory)
    manifest = fields(
        decode(read_input(directory / "manifest.json")),
        {"version", "search", "curves", "commitment"},
    )
    if manifest["version"] != VERSION or not isinstance(manifest["curves"], dict):
        raise CaseError("Invalid trial inventory.")
    settings(manifest["search"])
    if not 1 <= len(manifest["curves"]) <= 128 * len(ARMS):
        raise CaseError("Invalid number of curves.")
    for key in manifest["curves"]:
        if not re.fullmatch("[0-9a-f]{24}", key):
            raise CaseError("Invalid curve identifier.")
    return manifest


def curve_at(directory: Path, manifest: Document, key: str) -> Document:
    raw = read_input(directory / f"{key}.json")
    if digest(raw) != manifest["curves"][key]:
        raise CaseError("Trial curve changed. Restore the frozen inputs.")
    curve = fields(decode(raw), {"time", "flux"})
    times = [number(v, "time") for v in rows(curve["time"], "time")]
    flux = [number(v, "flux") for v in rows(curve["flux"], "flux")]
    if (
        len(times) != len(flux)
        or not 16 <= len(times) <= 40000
        or sorted(set(times)) != times
        or times[0] != 0
        or times[-1] > 10000
        or max(map(abs, flux)) > 1e8
    ):
        raise CaseError("Invalid trial series.")
    return curve
