"""Bind private observation revisions to the existing transit engines."""

import sqlite3
from decimal import Decimal, localcontext
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from . import desk_archive as archive
from .evidence import CaseError, Document, decode, encode, fields, integer, number
from .storage import write_private

KINDS = ("periodic", "sparse", "contacts", "physical", "transit", "events", "vet")


def example(db: sqlite3.Connection, partial: bool) -> Document:
    """Preserve inspectable synthetic CSV through the same clock and quality audit."""
    import numpy as np

    from .physical_disk import moments

    day = np.arange(2016) / 240
    # Nine samples within each 300 s exposure. The rear conjunction cannot occult.
    sample = day[:, None] + (np.arange(9) - 4) * 300 / (9 * 86400)
    angle = (sample - 1) * (2 * np.pi / 3.2)
    distance = np.hypot(9.14 * np.sin(angle), 0.43 * np.cos(angle))
    blocked = moments(distance, np.full_like(distance, 0.09))
    profile = (blocked @ np.array([0.4, 0.8, -0.2])) / (1 - 0.4 / 3 - 0.2 / 6)
    loss = np.where(np.cos(angle) > 0, profile, 0).mean(axis=1)
    flux = 1 - loss + np.random.default_rng(663).normal(0, 0.00023, len(day))
    keep = ((day > 0.99) & (day < 1.8)) if partial else abs(day - 4.2) > 0.32
    csv = "slot,btjd,SAP_FLUX,error\n" + "".join(
        f"{i},{day[i]:.14f},{flux[i]:.12f},0.00023\n" for i in np.flatnonzero(keep)
    )
    mapping = dict(
        target="Simulation · partial" if partial else "Simulation · two dips",
        observation="Interrupted visit" if partial else "Gapped visit",
        product="Simulated aperture photometry",
        release="1",
        release_notes="Circular orbit, P 3.2 d, epoch 2457001 JD TDB, radius ratio 0.09. Seed 663.",
        columns=dict(time="btjd", flux="SAP_FLUX", error="error", cadence="slot"),
        kind="flux",
        unit="relative",
        clock="BTJD_TDB",
        stamp="middle",
        cadence_s=360,
        exposure_s=300,
    )
    request = dict(mapping=mapping, file=archive.pack(csv.encode()))
    key = archive.import_data(db, request)["id"]
    data = archive.import_data(db, dict(request, save=True, preview=key))
    return dict(id=key, saved=data["saved"])


def _visit(
    db: sqlite3.Connection, root: Path, index: int, key: str, sigma: object, mask: list[int]
) -> tuple[Document, Document]:
    row = archive.source(db, key)
    obs = archive.observation(db, key)
    report = decode(row["audit"])
    by_row = {r["row"]: r for r in report["rows"]}
    usable = [
        s
        for s in obs.samples.values()
        if s.quality == 0 and s.time is not None and s.flux is not None and s.cadence not in mask
    ]
    if not usable:
        raise CaseError("Each visit needs usable flux after masking.")
    widths = {by_row[s.row]["exposure_s"] for s in usable}
    if len(widths) != 1:
        raise CaseError("Separate differing exposure widths into distinct visits.")
    level = median(s.flux for s in usable if s.flux is not None)
    if level <= 0:
        raise CaseError("Check the median flux in each visit.")
    errors: float | list[float]
    if sigma is None:
        errors = []
        included = {s.row for s in usable}
        for s in obs.samples.values():
            if s.row not in included:
                # Periodic inputs expect a positive placeholder even on excluded rows.
                errors.append(1.0)
                continue
            error = by_row[s.row]["error"]
            if error is None:
                raise CaseError("Supply a positive uncertainty in ppm or import measured errors.")
            errors.append(float(error) * 1e6 / level)
    else:
        errors = number(sigma, "uncertainty")
    name = f"visit-{index}.json"
    write_private(root / name, row["prepared"])
    return dict(table=name, exposure_s=widths.pop(), uncertainty_ppm=errors, mask=mask), report


def _assumptions(root: Path, target: str, p: Document) -> Path:
    # The browser can supply a stellar document, never a filename or a path.
    star = None
    if p.get("profile") is not None:
        profile = fields(p["profile"], {"file", "tic", "solution"})
        write_private(root / "stellar.json", archive.binary(profile["file"], 256 * 1024))
        star = dict(file="stellar.json", tic=profile["tic"], solution=profile["solution"])
    host = dict(name="Adopted host", fraction=p["fraction"], limb=p.get("limb"), star=star)
    doc = dict(target=target, band=p["band"], state=p["state"], albedos=[0, 0.3, 0.7], hosts=[host])
    path = root / "assumptions.json"
    write_private(path, encode(doc))
    return path


def _link(db: sqlite3.Connection, params: Document, keys: list[str]) -> Document | None:
    """Use only a verified parent clock on the same visits, in the same order."""
    from .desk_science import record

    link = params.get("link")
    if link is None:
        return None
    old = record(db, link["run"])
    if old["kind"] != "periodic" or [old["parent"], *old["params"].get("visits", [])] != keys:
        raise CaseError("Choose a search on these exact revisions before using its clock.")
    linked: Document = old["result"]
    return linked


def _clock(data: Document, index: int) -> list[str]:
    choices = data["alternatives"]
    choice = choices[integer(index, "clock index", 0, len(choices) - 1)]
    with localcontext() as ctx:
        ctx.prec = 60
        epoch = Decimal(data["origin"]) + Decimal(str(choice["epoch"]))
        return [
            format(epoch.quantize(Decimal("1e-18")), "f"),
            str(choice["period"]),
            str(choice["hours"]),
        ]


def calculate(db: sqlite3.Connection, parent: str, kind: str, params: Document) -> Document:
    from . import contact_cli, periodic_cli, physical_cli, sparse_cli
    from .periodic_events import detail
    from .periodic_inputs import load

    keys = [parent, *params.get("visits", [])]
    if len(keys) > 16 or len(set(keys)) != len(keys):
        raise CaseError("Use at most sixteen distinct visits.")
    previous = _link(db, params, keys)
    masks: list[list[int]] = [[] for key in keys]
    if previous is not None:
        if kind not in ("periodic", "contacts", "physical", "vet"):
            raise CaseError("Start this comparison from the original visits.")
        for i, sect in enumerate(previous["sectors"]):
            masks[i] = list(map(int, sect["masked"]))
        if kind == "periodic":
            index = integer(
                params["link"]["index"], "mask index", 0, len(previous["alternatives"]) - 1
            )
            chosen = previous["alternatives"][index]
            for event in chosen["events"]:
                for j in event["in_box"]:
                    row = previous["rows"][j]
                    masks[row["sector"]].append(int(row["cadence"]))
    with TemporaryDirectory() as directory:
        root = Path(directory)
        spec = root / "search.json"
        visits = []
        audits = []
        for i, key in enumerate(keys):
            visit, audit = _visit(db, root, i, key, params.get("sigma"), masks[i])
            visits.append(visit)
            audits.append(audit)
        layout = fields(
            params["grid"],
            {
                "period_days",
                "duration_hours",
                "depth_ppm",
                "density_g_cm3",
                "drift_fraction",
                "threshold",
            },
        )
        write_private(spec, encode(dict(layout, sources=visits)))
        series = load(spec)
        if kind == "periodic":
            result = periodic_cli.analyze(spec, None)
            if params.get("cell") is not None:
                grid = result["grid"]
                step = grid[integer(params["cell"], "period index", 0, len(grid) - 1)]
                if step["peak"] is None:
                    raise CaseError("This period has no supported peak.")
                result["alternatives"].append(
                    detail(series, dict(step["peak"], kind="selected"), None)
                )
            for i, peak in enumerate(result["alternatives"]):
                peak["clock"] = _clock(result, i)
        elif kind == "transit":
            from .transit_cli import analyze

            result = analyze(spec)
            if "forecast" in params:
                from .desk_science import record
                from .transit_forecast import reveal
                from .transit_kernel import Series

                earlier = record(db, params["forecast"])
                prediction = result["prediction"]
                if (
                    earlier["kind"] != "transit"
                    or earlier["parent"] != parent
                    or earlier["params"].get("visits", []) != keys[1:]
                    or earlier["result"]["later"] is not None
                    or not prediction
                    or encode(earlier["result"]["prediction"]) != encode(prediction)
                ):
                    raise CaseError(
                        "Frozen prediction changed. Check the training visits and settings."
                    )
                # Only touch the held-out source after the original prediction replays.
                later = params["later"]
                if later in keys:
                    raise CaseError("Keep the later visit out of the training set.")
                follow, _ = _visit(db, root, len(keys), later, params.get("sigma"), [])
                path = root / "follow.json"
                write_private(path, encode(dict(layout, sources=[follow])))
                result["later"] = reveal(
                    Series.prepare(series), Series.prepare(load(path)), prediction
                )
                result["later"]["revision"] = later
        elif kind == "events":
            from .event_search import find

            if len(visits) != 1:
                raise CaseError("Use one normalized visit for the learned comparison.")
            model = root / "model.json"
            curve = root / "series.json"
            write_private(model, archive.binary(params["model"]))
            write_private(
                curve,
                encode(
                    dict(
                        id=parent,
                        target=series.target,
                        source=series.spec,
                        time=[float(r["jd"]) for r in series.rows],
                        flux=[1 + r["ppm"] / 1e6 for r in series.rows],
                        seconds=visits[0]["exposure_s"],
                    )
                ),
            )
            result = find(curve, model, refit=True)["result"]
            result.update(target=series.target, rows=series.rows, sectors=series.sectors)
        elif kind == "sparse":
            result = sparse_cli.analyze(spec, params.get("pair"))
        else:
            if previous is not None:
                clock = _clock(previous, params["link"]["index"])
                origin = "searched"
            else:
                clock = params["clock"]
                origin = "unknown"
            if (
                not isinstance(clock, list)
                or len(clock) != 3
                or not all(isinstance(c, str) for c in clock)
            ):
                raise CaseError("Give epoch, period and duration.")
            if kind == "vet":
                from .vet_cli import analyze as vet

                result = vet(
                    spec,
                    clock,
                    origin=origin,
                    rotation=params.get("rotation"),
                    error=number(params.get("error", 0), "clock error"),
                    trials=integer(params.get("trials", 99), "trials", 39, 999),
                    assumptions=_assumptions(root, series.target, params)
                    if params.get("profile")
                    else None,
                )
                result.update(rows=series.rows)
            elif kind == "contacts":
                result = contact_cli.analyze(
                    spec, clock, origin, params["state"], params.get("host")
                )
            elif kind == "physical":
                result = physical_cli.analyze(
                    spec, clock, _assumptions(root, series.target, params), origin
                )
            else:
                raise CaseError("Unsupported transit calculation.")
        for i, sector in enumerate(result["sectors"]):
            sector.update(revision=keys[i], clock=audits[i]["clock"]["input"], unit=series.unit)
        for row in result["rows"]:
            r = audits[row["sector"]]["rows"][int(row["row"])]
            row["native"] = r["native"]["time"]
            row["native_flux"] = r["native"]["flux"]
        return result


def bands(db: sqlite3.Connection, request: Document) -> Document:
    """Compare one visit on the frozen trial and a draft duration without refitting."""
    from .desk_science import record
    from .measurement import Window, compute

    run = record(db, request["run"])
    if run["kind"] != "contacts":
        raise CaseError("Select a saved contact measurement.")
    result = run["result"]
    visits = result["sectors"]
    sector = visits[integer(request["visit"], "visit", 0, len(visits) - 1)]
    events = result["events"]
    event = events[integer(request["index"], "event", 0, len(events) - 1)]
    obs = archive.observation(db, sector["revision"])
    mask = {str(c): True for c in sector["masked"]}
    with localcontext() as ctx:
        ctx.prec = 60
        offset = Decimal(event["expected"]) - Decimal(obs.metadata["reference_jd"])
        center = format(offset.quantize(Decimal("1e-18")), "f")

    def measure(duration: float) -> Document:
        if not 0.01 <= duration <= 240 or duration >= 6 * result["trial"]["period_days"]:
            raise CaseError("Select a duration shorter than a quarter period.")
        win = Window(center, format(Decimal(str(duration)), "f"), 17, minimum=5)
        return compute(obs, mask, win)

    return dict(
        before=measure(result["trial"]["hours"]),
        after=measure(number(request["hours"], "duration")),
    )
