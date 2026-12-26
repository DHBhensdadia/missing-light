"""Offline replay. Freezing and revealing take separate files and commands."""

import argparse
import sys
from pathlib import Path

from .evidence import CaseError, Document, encode
from .inspection import render_view


def configure(parser: argparse.ArgumentParser) -> None:
    modes = parser.add_subparsers(dest="action", required=True)
    freeze = modes.add_parser("freeze", help="fit and save scores without later outcomes")
    freeze.add_argument("input", type=Path)
    freeze.add_argument("--save", type=Path, required=True)
    verify = modes.add_parser("verify", help="repeat the fit and compare the complete record")
    verify.add_argument("input", type=Path)
    verify.add_argument("frozen", type=Path)
    reveal = modes.add_parser("reveal", help="evaluate frozen scores against later evidence")
    reveal.add_argument("frozen", type=Path)
    reveal.add_argument("answers", type=Path)
    for mode in (freeze, reveal):
        mode.add_argument("--html", type=Path)
    for mode in (freeze, verify, reveal):
        mode.add_argument("--json", action="store_true")


def run(args: argparse.Namespace) -> int:
    from .job_plan import fingerprint, write_new
    from .replay_inputs import outcomes
    from .replay_metrics import reveal
    from .replay_models import freeze, restore

    try:
        payload: Document
        if args.action == "freeze":
            payload = freeze(args.input)
            record = payload["record"]
            write_new(args.save, (encode(payload) + "\n").encode())
        else:
            record = restore(args.frozen)
            payload = dict(record=record, checksum=fingerprint(record))
            if args.action == "verify":
                if freeze(args.input, version=record["version"])["checksum"] != payload["checksum"]:
                    raise CaseError("The recomputed predictions or study inputs differ.")
                payload = dict(verified=True, checksum=payload["checksum"])
            else:
                payload.update(reveal(record, outcomes(args.answers, record)))
        if getattr(args, "html", None):
            html = render_view(payload, "replay")
            with args.html.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(html)
        if args.json:
            print(encode(payload))
        else:
            print(
                record["catalogue"]["kind"],
                "·",
                record["cutoff"],
                "·",
                len(record["cases"]),
                "queries ·",
                sum(r["decision"] is None for r in record["cases"]),
                "abstentions",
            )
            print("Replay", args.action, "·", payload["checksum"])
            for gap in record["catalogue"]["gaps"]:
                print("Partial reconstruction ·", gap)
            for basis, report in payload.get("analysis", {}).items():
                p = report["pooled"]
                print(
                    basis,
                    "·",
                    p["adjudicated"],
                    "binary outcomes ·",
                    p["policy"]["errors"],
                    "errors among",
                    p["policy"]["known"],
                    "evaluated answers",
                )
        return 0
    except (
        CaseError,
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        ArithmeticError,
    ) as exc:
        reason = str(exc)
    if args.json:
        print(encode(dict(error=reason)))
    else:
        print("Replay failed.", reason, file=sys.stderr)
    return 2
