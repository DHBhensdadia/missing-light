"""Produce a portable, read-only view of the existing window measurement."""

import argparse
import base64
import hashlib
import math
import sys
from decimal import Context, Decimal, localcontext
from importlib.resources import files
from pathlib import Path
from statistics import median

from .evidence import CaseError, Document, Observation, encode, read_input
from .measurement import BANDS, METHOD, Window, compute


def configure(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("table", type=Path, help="prepared observation JSON")
    cmd.add_argument(
        "--center", required=True, help="TDB day offset in the table's reference frame"
    )
    cmd.add_argument("--duration-hours", required=True)
    cmd.add_argument("--minimum", type=int, default=10, help="required per band (default 10)")
    cmd.add_argument("--seed", type=int, default=0, help="bootstrap seed (default 0)")
    cmd.add_argument("--simulated", action="store_true", help="identify synthetic observations")
    cmd.add_argument("--output", required=True, type=Path, help="new local .html file")


def _axis(rows: list[Document]) -> list[str]:
    values = [Decimal(r["flux"]) for r in rows if not r["excluded"]]
    if not values:
        return []
    low, high = min(values), max(values)
    width = high - low
    for row in rows:
        if not row["excluded"]:
            row["y"] = float((Decimal(row["flux"]) - low) / width) if width else 0.5
    if not width:
        return [str(low)]
    ticks = [low + width * i / 4 for i in range(5)]
    for precision in range(4, 24):
        labels = [format(x, f".{precision}g") for x in ticks]
        if len(set(labels)) == len(ticks):
            return labels
    return [str(x) for x in ticks]


def evidence(obs: Observation, window: Window, *, simulated: bool = False) -> Document:
    result = compute(obs, {}, window)
    members = result.pop("members")
    bands = {c: b for b in BANDS for c in members[b]}
    medians = {}
    for band in BANDS:
        vals = [obs.sample(c).flux for c in members[band]]
        value = median([v for v in vals if v is not None]) if vals else None
        if value is not None and not math.isfinite(value):
            raise CaseError("Median overflow. Rescale the flux before inspecting.")
        medians[band] = value
    rows: list[Document] = []
    untimed = 0
    with localcontext(Context(prec=50)):
        center = Decimal(window.center)
        duration = Decimal(window.duration_hours)
        for sample in obs.samples.values():
            if sample.time is None:
                untimed += 1
                continue
            hours = (Decimal(sample.time) - center) * 24
            if abs(hours) > duration * 2:
                continue
            excluded = []
            if sample.quality:
                excluded.append(f"Flag {sample.quality}")
            if sample.flux is None:
                excluded.append("Missing flux")
            rows.append(
                dict(
                    row=str(sample.row),
                    cadence=str(sample.cadence),
                    time=sample.time,
                    hours=str(hours),
                    x=float(hours / (4 * duration) + Decimal("0.5")),
                    flux=None if sample.flux is None else str(sample.flux),
                    quality=str(sample.quality),
                    band=bands.get(sample.cadence),
                    excluded=excluded,
                )
            )
        rows.sort(key=lambda r: (Decimal(r["time"]), int(r["row"])))
        initial = min(
            range(len(rows)),
            key=lambda i: (bool(rows[i]["excluded"]), abs(Decimal(rows[i]["hours"]))),
            default=None,
        )
        ticks = _axis(rows)
    return dict(
        meta=obs.metadata,
        fingerprint=obs.fingerprint,
        rows=rows,
        initial=initial,
        ticks=ticks,
        untimed=untimed,
        total=len(obs.samples),
        result=result,
        medians=medians,
        method=METHOD,
        window=window.manifest(),
        simulated=simulated,
    )


def render(data: Document, *, linked: bool = False) -> str:
    return render_view(data, "linked" if linked else "inspect")


def render_view(data: Document, view: str) -> str:
    assets = files("missing_light").joinpath("view")
    script = assets.joinpath(f"{view}.js").read_text(encoding="utf-8")
    style = assets.joinpath("inspect.css").read_text(encoding="utf-8")
    if view in ("joint", "dynamics", "light", "population"):
        shared = assets.joinpath("series.js").read_text(encoding="utf-8").rstrip()
        script = script.replace("/* @SERIES@ */", shared)
        style += assets.joinpath("follow.css").read_text(encoding="utf-8")
        if view in ("dynamics", "light", "population"):
            style += assets.joinpath("joint.css").read_text(encoding="utf-8")
    if view != "inspect":
        style += assets.joinpath(f"{view}.css").read_text(encoding="utf-8")
    template = assets.joinpath(f"{view}.html").read_text(encoding="utf-8")
    # Embed data last, as inert JSON. Keep even hostile closing tags out of HTML.
    safe = encode(data).replace("<", r"\u003c")
    template = template.replace("@JS@", script)
    inline = template.split("<script>", 1)[1].split("</script>", 1)[0]
    signature = base64.b64encode(hashlib.sha256(inline.encode()).digest()).decode()
    return template.replace("@HASH@", signature).replace("@CSS@", style).replace("@DATA@", safe)


def run(args: argparse.Namespace) -> int:
    try:
        if args.output.suffix.lower() != ".html":
            raise CaseError("Choose a new .html file.")
        obs = Observation.parse(read_input(args.table))
        window = Window(args.center, args.duration_hours, args.seed, minimum=args.minimum)
        data = evidence(obs, window, simulated=args.simulated)
        content = render(data)
        with args.output.open("x", encoding="utf-8", newline="\n") as output:
            output.write(content)
        print(
            f"Saved inspector with {len(data['rows'])} timed samples. "
            "Keep this file private with your observation."
        )
        return 0
    except FileExistsError:
        print("Output exists. Choose a new .html file.", file=sys.stderr)
    except CaseError as error:
        print(f"Inspection error: {error}", file=sys.stderr)
    except (ImportError, OSError) as error:
        print(
            f"Inspection failed ({type(error).__name__}). Check files and run doctor.",
            file=sys.stderr,
        )
    return 2
