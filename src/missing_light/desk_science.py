"""Observation workbench calculations. Never infer an observing clock from a column."""

import platform
import sqlite3
from decimal import Decimal, localcontext
from importlib.metadata import version
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from . import baseline_inspect, survey_inventory, targets
from .baseline import Settings
from .desk_archive import binary, now, observation
from .evidence import CaseError, Document, Observation, decode, encode, integer, number
from .job_plan import fingerprint
from .linked import Clock
from .reference import star
from .storage import write_private


def match(data: Document) -> Document:
    catalogue = decode(binary(data["file"]))
    if not isinstance(catalogue, dict) or not isinstance(catalogue.get("stars"), list):
        raise CaseError("Choose a dated star catalogue.")
    if any(isinstance(s, dict) and s.get("epoch") is None for s in catalogue["stars"]):
        return dict(
            review=True,
            identity=None,
            matches=[],
            unresolved=catalogue["stars"],
            reason="Missing catalogue epoch. Supply it before projecting or matching records.",
        )
    coord = data.get("coords")
    if coord is not None and (not isinstance(coord, list) or len(coord) != 2):
        raise CaseError("Choose a name or a coordinate pair.")
    result = targets.resolve(
        catalogue,
        epoch=data["epoch"],
        radius=data["radius"],
        name=data.get("name"),
        coords=(coord[0], coord[1]) if coord else None,
    )
    origins = {star(row["id"]): row for row in catalogue["stars"]}
    for candidate in result["matches"]:
        candidate["native"] = origins[candidate["id"]]
    return result


def inventory(data: Document) -> Document:
    with TemporaryDirectory() as name:
        root = Path(name)

        def put(key: str, value: object) -> Path:
            path = root / key
            write_private(path, binary(value, 32 * 1024**2))
            return path

        local = [put(f"{i}.fits", value) for i, value in enumerate(data.get("products", []))]
        return survey_inventory.inventory(
            put("targets.csv", data["targets"]),
            put("files.txt", data["index"]),
            sector=data["sector"],
            cadence=data["cadence"],
            processing=data["processing"],
            parent=put("parent.csv", data["parent"]) if data.get("parent") else None,
            other_cadence_targets=put("other.csv", data["other"]) if data.get("other") else None,
            local=local or None,
            release=data.get("release") if local else None,
        )


def lag(obs: Observation, count: int, seconds: float) -> Document:
    """Pair by exact slot lag, then check time separation, never interpolate."""
    count = integer(count, "slot lag", 1, 1000000)
    if seconds <= 0:
        raise CaseError("A positive nominal cadence is required.")
    samples = {
        s.cadence: s
        for s in obs.samples.values()
        if s.quality == 0 and s.flux is not None and s.time is not None
    }
    elapsed = Decimal(str(seconds)) * count
    tolerance = max(Decimal("0.001"), Decimal(str(seconds)) / 100)
    differences = []
    with localcontext() as ctx:
        ctx.prec = 60
        for key, s in samples.items():
            other = samples.get(key + count)
            if other is None:
                continue
            dt = (Decimal(other.time or "0") - Decimal(s.time or "0")) * 86400
            if abs(dt - elapsed) <= tolerance and other.flux is not None and s.flux is not None:
                differences.append(abs(other.flux - s.flux))
    return dict(
        pairs=len(differences),
        seconds=float(elapsed),
        tolerance_s=float(tolerance),
        median_absolute_difference=median(differences) if differences else None,
    )


def environment() -> Document:
    root = Path(__file__).parent
    return dict(
        python=platform.python_version(),
        numpy=version("numpy"),
        astropy=version("astropy"),
        package=version("missing-light"),
        implementation=fingerprint(
            {p.name: p.read_text(encoding="utf-8") for p in sorted(root.glob("*.py"))}
        ),
    )


def calculate(db: sqlite3.Connection, parent: str, kind: str, p: Document) -> Document:
    from . import desk_transits

    if kind in desk_transits.KINDS:
        return desk_transits.calculate(db, parent, kind, p)
    obs = observation(db, parent)
    gap = number(p["gap"], "gap hours")
    if bool(p.get("epoch")) != bool(p.get("period")):
        raise CaseError("Supply both epoch and period to protect a transit.")
    clock = Clock(p["epoch"], p["period"], p["duration"]) if p.get("epoch") else None
    if kind == "baseline":
        cfg = Settings(p["method"], number(p["window"], "window hours"), gap)
        breaks = [integer(v, "break cadence") for v in p.get("breaks", [])]
        return baseline_inspect.inspect(obs, cfg, breaks, clock)
    if kind != "variability":
        raise CaseError("Choose a supported analysis.")
    from .trial_design import settings
    from .variability import inspect

    grid = settings(p["grid"])
    if len(grid["periods"]) * len(obs.samples) > 2000000:
        raise CaseError("Use a smaller grid in the workspace.")
    if clock and float(clock.duration) != grid["hours"]:
        raise CaseError("Use the same protection and search duration.")
    keys = [*p.get("references", []), *p.get("holdouts", [])]
    if len(keys) > 16 or parent in keys or len(set(keys)) != len(keys):
        raise CaseError("Use at most 16 distinct reference and control observations.")
    refs = [observation(db, k) for k in p.get("references", [])]
    checks = [observation(db, k) for k in p.get("holdouts", [])]

    return inspect(
        obs,
        grid,
        gap,
        (number(p["low"], "minimum days"), number(p["high"], "maximum days")),
        number(p["exposure"], "exposure seconds"),
        clock,
        refs,
        checks,
    )


def scientific(value: object) -> object:
    """Exclude only profiling timings from the numerical equality test."""
    if isinstance(value, dict):
        return {k: scientific(v) for k, v in value.items() if k != "seconds"}
    if isinstance(value, list):
        return [scientific(x) for x in value]
    return value


def _first_change(before: object, after: object, path: str = "result") -> Document | None:
    """Locate the first changed value in two canonical JSON trees."""
    if isinstance(before, dict) and isinstance(after, dict):
        for k in sorted(before.keys() | after.keys()):
            location = f"{path}.{k}"
            if k not in before or k not in after:
                return dict(
                    field=location,
                    saved="present" if k in before else "missing",
                    replay="present" if k in after else "missing",
                )
            change = _first_change(before[k], after[k], location)
            if change:
                return change
        return None
    if isinstance(before, list) and isinstance(after, list):
        if len(before) != len(after):
            return dict(field=f"{path}.length", saved=str(len(before)), replay=str(len(after)))
        for i, (a, b) in enumerate(zip(before, after, strict=True)):
            change = _first_change(a, b, f"{path}[{i}]")
            if change:
                return change
        return None
    if (
        type(before) is type(after)
        and before == after
        and (
            not isinstance(before, float)
            or (isinstance(after, float) and before.hex() == after.hex())
        )
    ):
        return None
    return dict(field=path, saved=encode(before)[:256], replay=encode(after)[:256])


def analyse(db: sqlite3.Connection, parent: str, kind: str, params: Document) -> Document:
    env = environment()
    result = calculate(db, parent, kind, params)
    key = fingerprint([parent, kind, params, env, result])
    db.execute(
        "INSERT OR IGNORE INTO runs VALUES(?,?,?,?,?,?,?)",
        (key, parent, now(), kind, encode(params), encode(env), encode(result)),
    )
    return record(db, key)


def record(db: sqlite3.Connection, key: str, *, replay: bool = False) -> Document:
    row = db.execute("SELECT * FROM runs WHERE id=?", (key,)).fetchone()
    if not row:
        raise CaseError("Missing run.")
    out = dict(row)
    for k in ("params", "engine", "result"):
        out[k] = decode(out[k])
    parent, kind, params, env, result = (
        out[k] for k in ("parent", "kind", "params", "engine", "result")
    )
    if fingerprint([parent, kind, params, env, result]) != key:
        raise CaseError("The historical record changed. Restore the verified copy.")
    if replay:
        current = environment()
        out["current"] = current
        # Never replace the historical result, even when the engine matches.
        observation(db, parent)
        if current != env:
            out["comparison"] = "Environment changed · recomputation withheld"
        else:
            actual = calculate(db, parent, kind, params)

            saved = scientific(result) if kind == "variability" else result
            repeated = scientific(actual) if kind == "variability" else actual
            if fingerprint(saved) == fingerprint(repeated):
                out["comparison"] = "Exact scientific match"
            else:
                out["comparison"] = "Numerical drift · preserve both measurements"
                out["difference"] = _first_change(saved, decode(encode(repeated)))
            out["recomputed"] = actual
    return out


def product(kind: str, data: Document) -> Document:
    """Use the installed survey readers. Validation must be explicitly revealed."""
    from .fits_source import integrity
    from .flux_pair import compare_flux
    from .survey_context import RUN, stellar_profile, validation

    if kind == "validation" and data.get("reveal") is not True:
        return {"status": "withheld"}
    raw = binary(data["file"], 32 * 1024**2)
    if kind == "integrity":
        return integrity(raw)
    with TemporaryDirectory() as folder:
        root = Path(folder)
        if kind == "validation":
            filename = data["name"]
            if not isinstance(filename, str) or not RUN.fullmatch(filename):
                raise CaseError("Choose the original SPOC DVR XML filename.")
            path = root / filename
            write_private(path, raw)
            return validation(path, data["tic"], data["tce"], reveal=True)
        if kind == "profile":
            path = root / "profile.json"
            write_private(path, raw)
            return stellar_profile(path, data["tic"], data["solution"])
        path = root / "observation.fits"
        write_private(path, raw)
        return compare_flux(
            path,
            Clock(
                data["epoch"],
                data["period"],
                data["duration"],
                integer(data["minimum"], "minimum", 1),
            ),
            data["threshold"],
        )
