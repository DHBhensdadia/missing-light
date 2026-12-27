"""Check and recover a local store without replacing an active database."""

import argparse
import sqlite3
import sys
from pathlib import Path

from .evidence import CaseError, Document, encode


def configure(parser: argparse.ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="action", required=True)
    for name, description in (
        ("create", "save a consistent copy of one local database"),
        ("verify", "check a closed backup against its original receipt"),
        ("restore", "recover a checked backup to a new working database"),
    ):
        cmd = actions.add_parser(
            name, help=description, description=description, allow_abbrev=False
        )
        cmd.add_argument("source", type=Path, metavar="DATABASE" if name == "create" else "BACKUP")
        if name != "verify":
            cmd.add_argument("--out", type=Path, required=True, help="new private file")
            cmd.add_argument(
                "--reserve-mib", type=int, default=64, help="free space to leave (64 MiB)"
            )
        if name != "create":
            cmd.add_argument("--expect", required=True, metavar="SHA256", help="original checksum")
        cmd.add_argument("--json", action="store_true", help="print a machine-readable receipt")


def execute(args: argparse.Namespace) -> Document:
    from . import snapshots

    if args.action == "create":
        return snapshots.create(args.source, args.out, args.reserve_mib)
    if args.action == "verify":
        return snapshots.verify(args.source, args.expect)
    return snapshots.restore(args.source, args.out, args.expect, args.reserve_mib)


def run(args: argparse.Namespace) -> int:
    try:
        result = execute(args)
    except KeyboardInterrupt:
        print("Interrupted. Check for a completed copy before retrying.", file=sys.stderr)
        return 130
    except (OSError, ValueError, sqlite3.Error, RecursionError, ArithmeticError) as exc:
        if isinstance(exc, FileExistsError):
            message = "Choose a new output path. The existing file is unchanged."
        elif isinstance(exc, CaseError):
            message = str(exc)
        else:
            message = "Check database integrity, permissions and available storage."
        if args.json:
            print(encode(dict(error=message)))
        else:
            print("Snapshot failed.", message, file=sys.stderr)
        return 2
    if args.json:
        print(encode(result))
    else:
        label = {"create": "Backup saved", "verify": "Backup verified", "restore": "Copy restored"}
        print(f"{label[args.action]} · {result['store']} · {result['bytes']:,} bytes")
        print("SHA-256", result["sha256"])
        if args.action == "create":
            print("Keep this checksum separately from the backup.")
    return 0
