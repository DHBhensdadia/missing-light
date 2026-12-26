"""Compare follow-up visits under distinct timing and equipment assumptions."""

import argparse
import sys
import warnings
from importlib.metadata import version
from pathlib import Path

from .evidence import CaseError, Document, decode, digest, encode, fields, read_input, text


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("plan", type=Path, help="private observing plan in JSON")
    parser.add_argument("--case", type=Path, help="replay a folio for contact clocks")
    parser.add_argument("--expect", help="trusted case digest, required with --case")
    parser.add_argument("--later", type=Path, help="compare a separate list of measured centres")
    parser.add_argument("--html", type=Path, help="save a new offline observing report")
    parser.add_argument(
        "--json", action="store_true", help="print the complete private calculation"
    )


def calculate(
    raw: bytes, case: Path | None = None, expected: str | None = None, later: bytes | None = None
) -> Document:
    from astropy.coordinates import SkyCoord, solar_system_ephemeris  # type: ignore[import-untyped]
    from astropy.utils import iers  # type: ignore[import-untyped]

    from .folio_case import MAX_RESULT, read_file, verify
    from .night_clock import bounded, compare, forecasts, items
    from .night_precision import instrument, precision
    from .night_sky import Observatory, visibility
    from .targets import position

    plan = fields(
        decode(raw),
        {
            "format",
            "target",
            "kind",
            "ra",
            "dec",
            "clock",
            "depth_ppm",
            "before_min",
            "after_min",
            "models",
            "sites",
        },
    )
    if plan["format"] != "night/1" or plan["clock"] != "BJD_TDB":
        raise CaseError("Use night/1 and confirm a barycentrically corrected BJD_TDB clock.")
    if plan["kind"] not in ("simulation", "observation"):
        raise CaseError("State whether the input is a simulation or observation.")
    label = text(plan["target"], "target")
    star = SkyCoord(*position(plan["ra"], plan["dec"]), unit="deg", frame="icrs")
    depth = bounded(plan["depth_ppm"], "expected depth", 0.001, 1e6)
    before, after = [bounded(plan[key], key, 0, 360) for key in ("before_min", "after_min")]
    if (case is None) != (expected is None):
        raise CaseError("Provide --case and its trusted --expect digest together.")
    fit = None
    if case is not None:
        receipt = verify(case, expected)
        n = len(receipt["history"])
        meta = receipt["history"][-1]["meta"]
        if label != meta["target"] or plan["kind"] != meta["request"]["kind"]:
            raise CaseError("The plan must match the case target and data origin.")
        fit = decode(read_file(case / f"v{n:02}" / "fit.json", MAX_RESULT))
    windows = forecasts(plan["models"], before, after, fit)
    sites = items(plan["sites"], "sites", 1, 8)
    if len(sites) * len(windows) > 32:
        raise CaseError("Select up to 32 combinations of site and event.")
    configs = []
    names = set()
    details = []
    for site in sites:
        obs = Observatory(site)
        if obs.name in names:
            raise CaseError("Use distinct site names.")
        names.add(obs.name)
        assert isinstance(site, dict)
        cam = instrument(site["instrument"])
        # Keep historical time streams out of the shareable view.
        camera = None
        if cam:
            camera = cam.copy()
            h = camera.pop("history")
            if h:
                camera.update(history_source=h["source"], history_cadence_s=h["cadence_s"])
        details.append(dict(site, instrument=camera))
        configs.append((obs, cam))
    visits = []
    try:
        with (
            warnings.catch_warnings(),
            iers.conf.set_temp("auto_download", False),
            solar_system_ephemeris.set("builtin"),
        ):
            warnings.simplefilter("error")
            table = iers.IERS_A.open(iers.IERS_A_FILE)
            limits = dict(
                first_mjd=float(table["MJD"].value[0]),
                last_mjd=float(table["MJD"].value[-1]),
                predictive_mjd=float(table.meta["predictive_mjd"]),
            )
            with iers.earth_orientation_table.set(table):
                for i, w in enumerate(windows):
                    for j, (obs, cam) in enumerate(configs):
                        v = visibility(w, obs, star, limits)
                        v.update(
                            window=i,
                            observatory=j,
                            precision=precision(v, cam, obs.height, depth, obs.limit),
                        )
                        visits.append(v)
    except (Warning, RuntimeError) as exc:
        raise CaseError(
            "Time conversion unavailable. Check the bundled Earth orientation data."
        ) from exc
    return dict(
        format="night-result/1",
        target=label,
        kind=plan["kind"],
        clock=plan["clock"],
        ra=plan["ra"],
        dec=plan["dec"],
        depth_ppm=depth,
        before_min=before,
        after_min=after,
        sha256=digest(raw),
        case_sha256=expected,
        sites=details,
        limits=limits,
        software={
            k: version(k)
            for k in ("missing-light", "astropy", "astropy-iers-data", "tzdata", "numpy")
        },
        models=plan["models"],
        windows=windows,
        visits=visits,
        later=compare(windows, decode(later)) if later is not None else [],
        later_sha256=digest(later) if later is not None else None,
    )


def run(args: argparse.Namespace) -> int:
    from .folio_case import write
    from .inspection import render_view

    try:
        if args.html and (args.html.suffix.lower() != ".html" or args.html.exists()):
            raise CaseError("Choose a new HTML report file.")
        data = calculate(
            read_input(args.plan),
            args.case,
            args.expect,
            read_input(args.later) if args.later else None,
        )
        if args.html:
            write(args.html, render_view(data, "night").encode())
        if args.json:
            print(encode(data))
        else:
            print("Private planning scenario. No weather or telescope connection.")
            for v in data["visits"]:
                w = data["windows"][v["window"]]
                print(f"{w['model']} / {w['cycle']} / {v['site']} / {v['status']}")
                if "mid" in v:
                    print(" ", v["mid"]["local"], v["precision"]["status"])
                if w["duration_threshold_cycle"] is not None:
                    print(
                        "  Timing span reaches duration at or after this visit on cycle",
                        w["duration_threshold_cycle"],
                    )
                for warning in w["warnings"]:
                    print(" ", warning)
                if v["timing_exceeds_slot"]:
                    print("  Timing span reaches available time")
                if "reason" in v:
                    print(" ", v["reason"])
            for comparison in data["later"]:
                print(
                    comparison["model"],
                    comparison["cycle"],
                    "O-C (min)",
                    f"{comparison['delta_min']:+.2f}",
                    "inside" if comparison["inside"] else "outside",
                )
        return 0
    except (ValueError, TypeError, OSError, ArithmeticError, KeyError, RecursionError) as exc:
        message = (
            str(exc) if isinstance(exc, CaseError) else "Check the observing plan and local files."
        )
        if args.json:
            print(encode(dict(error=message)))
        else:
            print("Observing plan failed.", message, file=sys.stderr)
        return 2
