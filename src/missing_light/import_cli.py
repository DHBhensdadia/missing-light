"""Terminal access to local name resolution, file verification and import."""

import argparse
import sys
from pathlib import Path
from textwrap import fill

from .evidence import CaseError, Document, decode, encode, integer, read_input
from .fits_source import LIMIT, integrity
from .ingestion import ingest
from .targets import resolve


def configure(parser: argparse.ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="action", required=True)

    def action(name: str, help_text: str) -> argparse.ArgumentParser:
        cmd = actions.add_parser(name, help=help_text, description=help_text, allow_abbrev=False)
        cmd.add_argument("source", type=Path)
        cmd.add_argument("--json", action="store_true", help="write the complete evidence as JSON")
        return cmd

    find = action("resolve", "match a name or ICRS position in a local catalogue")
    query = find.add_mutually_exclusive_group(required=True)
    query.add_argument("--name")
    query.add_argument("--position", nargs=2, type=float, metavar=("RA", "DEC"))
    find.add_argument("--epoch", type=float, required=True, help="Julian year")
    find.add_argument("--radius", type=float, default=30, help="arcseconds (default 30)")
    action("check", "compare raw FITS checksums with Astropy")
    read = action("read", "inspect a TESS light curve or mapped personal observations")
    mode = read.add_mutually_exclusive_group()
    mode.add_argument("--map", type=Path, help="column and clock mapping JSON for CSV or FITS")
    mode.add_argument("--flux", choices=("SAP_FLUX", "PDCSAP_FLUX"), default="PDCSAP_FLUX")
    read.add_argument("--pixels", type=Path, help="companion TESS target pixel file")
    read.add_argument(
        "--save", type=Path, help="save originals, audit and eligible table to a new folder"
    )
    read.add_argument("--events", type=Path, help="documented cadence exclusions in JSON")
    read.add_argument("--exclude", action="append", default=[], metavar="ROW=REASON")
    read.add_argument(
        "--sort",
        action="store_true",
        help="order by cadence, or by time when no cadence column is mapped",
    )
    read.add_argument("--row", type=int, help="inspect one original zero-based row")
    read.add_argument("--timeline", action="store_true", help="show every loss interval")


def _file(path: Path) -> bytes:
    if not path.is_file():
        raise CaseError("Select an existing observation file.")
    with path.open("rb") as f:
        data = f.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise CaseError("Observation file exceeds 96 MiB.")
    return data


def _read(args: argparse.Namespace) -> Document:
    raw = _file(args.source)
    pixels = _file(args.pixels) if args.pixels else None
    excluded = {}
    for pair in args.exclude:
        left, sep, reason = pair.partition("=")
        if (
            not sep
            or not left.isascii()
            or not left.isdigit()
            or len(left) > 10
            or int(left) in excluded
        ):
            raise CaseError("Supply each exclusion once as ROW=REASON.")
        excluded[int(left)] = reason
    mapping = decode(read_input(args.map)) if args.map else None
    if args.map and not isinstance(mapping, dict):
        raise CaseError("Expected a column mapping object.")
    events = decode(read_input(args.events)) if args.events else []
    if not isinstance(events, list):
        raise CaseError("Expected a list of event intervals.")
    result = ingest(
        raw,
        mapping=mapping,
        pixels=pixels,
        flux=args.flux,
        exclude=excluded,
        reorder=args.sort,
        events=events,
    )
    report = result.report
    if args.row is not None:
        integer(args.row, "row", 0, len(report["rows"]) - 1)
    if args.save:
        result.save(args.save, raw, pixels)
    return report


def _show(report: Document, args: argparse.Namespace) -> None:
    c = report["coverage"]
    clock = report["clock"]
    state = "BLOCKED" if report["blockers"] else "READY"
    print(f"{state}  {report['mapping']['target']}  /  {report['mapping']['observation']}")
    print(f"Clock  {clock['input']}  {clock['stamp']}  /  {clock['correction']}")
    print(
        f"Usable  {c['usable']}/{c['slots']} slots  {c['duty']:.2%}  "
        f"nominal loss {c['nominal_lost_s']:.3f} s"
    )
    for level in ("blockers", "notices"):
        for item in report[level]:
            print(f"  {'STOP' if level == 'blockers' else 'NOTE'}  {item}")
    if args.row is not None:
        row = report["rows"][args.row]
        print(f"Row {row['row']}  cadence {row['cadence']}  quality {row['quality']}")
        print(f"  Original time  {row['native_time']}    BJD_TDB  {row.get('bjd_tdb')}")
        mapping = report["mapping"]
        unit = mapping["unit"]
        if mapping["kind"] == "magnitude":
            print(f"  Original magnitude  {row['native']['flux']} mag")
            unit = "relative"
        print(f"  Flux  {row['flux']} {unit}    uncertainty  {row['error']}")
        print(
            fill(
                "  " + (", ".join(row["causes"]) or "no row exclusions"),
                width=80,
                subsequent_indent="    ",
            )
        )
    if c["timeline"]:
        print("Lost cadences  /  inclusive ranges")
        for gap in c["timeline"] if args.timeline else c["timeline"][:5]:
            print(
                fill(
                    f"  {gap['first']}..{gap['last']}  " + ", ".join(gap["reasons"]),
                    width=80,
                    subsequent_indent="      ",
                )
            )
        if not args.timeline and len(c["timeline"]) > 5:
            print(f"  {len(c['timeline']) - 5} more intervals. Use --timeline.")
    if args.save:
        print("Saved originals and audit" + (" with table.json" if state == "READY" else ""))


def run(args: argparse.Namespace) -> int:
    try:
        if args.action == "resolve":
            data = resolve(
                decode(read_input(args.source)),
                epoch=args.epoch,
                radius=args.radius,
                coords=args.position,
                name=args.name,
            )
            if args.json:
                print(encode(data))
            else:
                print(f"Identity  {data['identity'] or 'unresolved'}  /  epoch {args.epoch:g}")
                for m in data["matches"]:
                    note = (
                        "motion unknown"
                        if m["motion_missing"]
                        else f"shift {m['shift_arcsec']:.3f}"
                    )
                    print(f"  {m['separation_arcsec']:9.3f} arcsec  {m['id']}  {note}")
                if data["review"]:
                    print("Review required. Check competing positions and motion.")
            return 1 if data["review"] else 0
        if args.action == "check":
            data = integrity(_file(args.source))
            if args.json:
                print(encode(data))
            else:
                for item in data["checks"]:
                    print(
                        f"{item['hdu']:<20} {item['status']:<13} "
                        f"raw {item['whole']}  Astropy {item['astropy_whole']}"
                    )
            return int(any(c["status"] != "verified" for c in data["checks"]))
        data = _read(args)
        if args.json:
            print(encode(data))
        else:
            _show(data, args)
        return int(bool(data["blockers"]))
    except CaseError as error:
        print(f"Import error: {error}", file=sys.stderr)
    except (ImportError, OSError) as error:
        print(
            f"Import failed ({type(error).__name__}). Check file access and run doctor.",
            file=sys.stderr,
        )
    return 2
