"""Transfer a private measurement, exchange survey keys or run a practice session."""

import argparse
import sqlite3
import sys
from pathlib import Path

from .evidence import CaseError, Document, encode


def configure(parser: argparse.ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="action", required=True)

    def command(name: str, description: str) -> argparse.ArgumentParser:
        sub = actions.add_parser(
            name, help=description, description=description, allow_abbrev=False
        )
        sub.add_argument("--json", action="store_true", help="write a machine-readable receipt")
        return sub

    make = command("build", "fit prepared visits and write a private case directory")
    make.add_argument("spec", type=Path)
    make.add_argument("output", type=Path)
    make.add_argument("--signal", required=True, help="stable signal ID within your study")
    make.add_argument("--kind", choices=["simulation", "observation"], required=True)
    make.add_argument("--clock", nargs=3, metavar=("JD_TDB", "DAYS", "HOURS"), required=True)
    make.add_argument("--origin", choices=["fixed", "searched", "unknown"], default="unknown")
    make.add_argument(
        "--flux-state", choices=["auto", "unknown", "aperture", "corrected"], default="auto"
    )
    make.add_argument("--host-fraction", type=float, nargs=2, metavar=("FRACTION", "ERROR"))
    make.add_argument("--author", required=True)
    make.add_argument("--reason", required=True)
    make.add_argument("--parent", type=Path, help="carry this verified case into the new revision")
    check = command("verify", "check all files and replay each measurement")
    check.add_argument("case", type=Path)
    check.add_argument("--expect", help="trusted SHA-256 of the manifest")
    survey = command("survey", "export private survey join keys and measurements to VOTable")
    survey.add_argument("release", type=Path)
    survey.add_argument("output", type=Path)
    teach = command("teach", "prepare a blind exercise from known reference cases")
    teach.add_argument("reference", type=Path)
    teach.add_argument("tables", type=Path)
    teach.add_argument("output", type=Path)
    teach.add_argument("cases", nargs="+", type=Path)
    advance = command("advance", "seal one practice return and issue the next page")
    advance.add_argument("lesson", type=Path)
    advance.add_argument("answers", type=Path)
    advance.add_argument("output", type=Path)


def perform(args: argparse.Namespace) -> Document:
    from .folio_case import build, verify, write
    from .folio_practice import advance, teach
    from .folio_tables import survey

    if args.action == "build":
        request = dict(
            signal=args.signal,
            kind=args.kind,
            clock=args.clock,
            origin=args.origin,
            state=args.flux_state,
            host=args.host_fraction,
            author=args.author,
            reason=args.reason,
        )
        return build(args.spec, args.output, request, args.parent)
    if args.action == "verify":
        data = verify(args.case, args.expect)
        return dict(
            verified=True,
            sha256=data["sha256"],
            revisions=len(data["history"]),
            latest=data["latest"],
        )
    if args.action == "survey":
        if args.output.suffix.lower() not in (".xml", ".vot"):
            raise CaseError("Choose a new .xml or .vot file.")
        write(args.output, survey(args.release))
        return dict(table=args.output.name, access="private")
    if args.action == "teach":
        return teach(args.reference, args.tables, args.cases, args.output)
    return advance(args.lesson, args.answers, args.output)


def run(args: argparse.Namespace) -> int:
    try:
        result = perform(args)
        print(encode(result) if args.json else " · ".join(f"{k} {v}" for k, v in result.items()))
        return 0
    except (
        CaseError,
        OSError,
        ValueError,
        TypeError,
        ArithmeticError,
        sqlite3.Error,
        KeyError,
        RecursionError,
    ) as error:
        message = (
            str(error)
            if isinstance(error, CaseError)
            else f"Check files and format ({type(error).__name__})."
        )
        if args.json:
            print(encode(dict(error=message)))
        else:
            print("Folio failed.", message, file=sys.stderr)
        return 2
