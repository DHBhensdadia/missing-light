"""Inspect a declared transit clock under named stellar assumptions."""

import argparse
import sys
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING

from .evidence import (
    CaseError,
    Document,
    decimal_days,
    decode,
    digest,
    encode,
    fields,
    integer,
    number,
    read_input,
    text,
)
from .inspection import render_view

if TYPE_CHECKING:
    from .periodic_inputs import Data


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("spec", type=Path, help="prepared visits")
    parser.add_argument("--clock", nargs=3, required=True, metavar=("JD_TDB", "DAYS", "HOURS"))
    parser.add_argument("--origin", choices=("fixed", "searched", "unknown"), default="unknown")
    parser.add_argument("--assumptions", type=Path, help="passband and host alternatives")
    parser.add_argument("--html", type=Path)
    parser.add_argument("--json", action="store_true")


def _scenarios(path: Path | None, data: "Data") -> Document:
    from .contact_events import Flux
    from .physical_disk import limb_nodes
    from .survey_context import stellar_profile

    column = data.sectors[0]["column"]
    if path is None:
        return dict(
            band="unspecified",
            state=Flux.resolve(column, "auto", None).state,
            albedos=[],
            sha256=None,
            hosts=[dict(name="Unit flux", fraction=1.0, limb=None, star=None)],
        )
    raw = read_input(path)
    spec = fields(decode(raw), {"target", "band", "state", "albedos", "hosts"})
    if spec["target"] != data.target:
        raise CaseError("Match assumptions to the observed target.")
    band = text(spec["band"], "passband")
    values = spec["albedos"]
    if not isinstance(values, list) or not 1 <= len(values) <= 8:
        raise CaseError("Provide one to eight Bond albedos.")
    albedos = sorted(number(a, "albedo") for a in values)
    if not 0 <= albedos[0] <= albedos[-1] <= 1 or len(set(albedos)) != len(values):
        raise CaseError("Use distinct albedos from zero to one.")
    hosts = spec["hosts"]
    if not isinstance(hosts, list) or not 1 <= len(hosts) <= 4:
        raise CaseError("Compare one to four host scenarios.")
    scenarios: list[Document] = []
    for item in hosts:
        case = fields(item, {"name", "fraction", "limb", "star"})
        name = text(case["name"], "host", 80)
        if any(c["name"] == name for c in scenarios):
            raise CaseError("Use distinct host names.")
        fraction = number(case["fraction"], "fraction")
        flux = Flux.resolve(column, spec["state"], [fraction, 0.0] if fraction != 1 else None)
        limb_nodes(case["limb"], band)
        stellar = None
        if case["star"] is not None:
            src = fields(case["star"], {"file", "tic", "solution"})
            prof = stellar_profile(
                path.parent / text(src["file"], "stellar file"),
                integer(src["tic"], "TIC", 1),
                text(src["solution"], "solution"),
            )
            sol = prof["solutions"][prof["selected"]]
            stellar = dict(
                tic=prof["tic"],
                solution=prof["selected"],
                reference=sol["reference"],
                sha256=prof["sha256"],
                estimates=sol["reported"],
            )
        scenarios.append(dict(name=name, fraction=fraction, limb=case["limb"], star=stellar))
    return dict(band=band, state=flux.state, albedos=albedos, sha256=digest(raw), hosts=scenarios)


def analyze(
    path: Path, clock: list[str], assumptions: Path | None = None, origin: str = "unknown"
) -> Document:
    from .periodic_inputs import load
    from .physical_disk import limb_nodes
    from .physical_events import collect
    from .physical_fit import fit
    from .physical_orbit import propagate

    data = load(path)
    epoch = float(Decimal(decimal_days(clock[0], "JD TDB")) - Decimal(data.origin))
    period, width = map(float, clock[1:])
    if (
        not 0.05 <= period <= 1000
        or not 0.01 <= width <= 240
        or period <= width / 6
        or origin not in ("fixed", "searched", "unknown")
    ):
        raise CaseError("Use a valid clock with period longer than four durations.")
    assumptions_doc = _scenarios(assumptions, data)
    events, audit = collect(data, epoch, period, width)
    supported = False
    cache: dict[tuple[float, bytes], list[tuple[Document, Document]]] = {}
    for scenario in assumptions_doc["hosts"]:
        nodes, _ = limb_nodes(scenario["limb"], assumptions_doc["band"])
        summaries: list[Document] = []
        scenario.update(fits=summaries, prior_sensitive=None)
        if not events:
            continue
        stellar = scenario["star"]
        estimates = stellar["estimates"] if stellar else {}
        key = (scenario["fraction"], nodes.tobytes())
        if key not in cache:
            cache[key] = fit(events, nodes, period, width, scenario["fraction"])
        for result, draws in cache[key]:
            orbit = propagate(draws, period, estimates, assumptions_doc["albedos"])
            summaries.append(dict(result, orbit=orbit))
            supported = True
        if len(summaries) == 2:
            a, b = [s["intervals"]["k"] for s in summaries]
            spread = a[2] - a[0]
            scenario["prior_sensitive"] = (
                abs(a[1] - b[1]) > 0.5 * spread or b[2] - b[0] < 0.6 * spread
            )
    return dict(
        version="physical/1",
        target=data.target,
        specification=data.spec,
        sectors=data.sectors,
        origin=data.origin,
        events=audit,
        rows=[dict(index=i, **data.rows[i]) for v in events for i in range(*v.info["rows"])],
        clock=dict(epoch=clock[0], period_days=period, hours=width, origin=origin),
        assumptions=assumptions_doc,
        status="conditional fit"
        if supported
        else "weak or incompatible signal"
        if events
        else "no complete windows",
    )


def run(args: argparse.Namespace) -> int:
    try:
        if args.html and (args.html.exists() or args.html.suffix.lower() != ".html"):
            raise CaseError("Choose a new .html file.")
        d = analyze(args.spec, args.clock, args.assumptions, args.origin)
        if args.html:
            report = render_view(d, "physical")
            with args.html.open("x", encoding="utf-8", newline="\n") as out:
                out.write(report)
        if args.json:
            print(encode(d))
        else:
            print("Physical transit ·", d["status"], "·", d["clock"]["origin"], "clock")
            for case in d["assumptions"]["hosts"]:
                print(case["name"], "· fixed flux fraction", case["fraction"])
                if case["prior_sensitive"]:
                    print("Radius sensitive to limb prior")
                for fit in case["fits"]:
                    print(fit["prior"], "k (16, 50, 84%)", *fit["intervals"]["k"])
                    for p in fit["paths"]:
                        print(p["label"], "b", p["model"]["b"], "Δχ²", round(p["delta_chi2"], 2))
                    if r := fit["orbit"].get("radius_earth"):
                        print("Earth radii", *r)
                    for warning in fit["warnings"] + fit["orbit"]["warnings"]:
                        print(warning)
            print(
                "Conditional on timing, stellar inputs and circular geometry. Keep reports private."
            )
        return 0
    except CaseError as exc:
        reason = str(exc)
    except (OSError, ImportError, ValueError, ArithmeticError, TypeError) as exc:
        reason = f"Check inputs and installation ({type(exc).__name__})."
    if args.json:
        print(encode(dict(version="physical/1", status="failed", reason=reason)))
    else:
        print("Physical fit failed.", reason, file=sys.stderr)
    return 2
