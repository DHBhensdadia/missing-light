"""Command line for offline seasonal searches."""

import argparse
import sqlite3
import sys
from pathlib import Path

from .evidence import CaseError, Document, encode
from .job_plan import estimate, load, prepare
from .job_store import accept, export_results, store
from .jobs import Budget, inspect_job
from .jobs import run as execute
from .storage import staged_directory


def configure(parser: argparse.ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="action", required=True)
    for name, description in (
        ("prepare", "snapshot a JSON specification and its prepared tables"),
        ("estimate", "time a trial per target without saving fits"),
        ("run", "run or resume the request in a local store"),
        ("status", "verify checkpoints or examine one target"),
        ("export", "write a complete return folder"),
        ("accept", "reconcile a return with its original request"),
    ):
        p = actions.add_parser(name, help=description, description=description, allow_abbrev=False)
        p.add_argument("source", type=Path, metavar="SPEC" if name == "prepare" else "REQUEST")
        p.add_argument("--json", action="store_true", help="print the full structured report")
        if name in ("prepare", "export"):
            p.add_argument("--out", required=True, type=Path, help="new directory")
        if name not in ("prepare", "estimate"):
            p.add_argument("--store", required=True, type=Path, help="local job SQLite file")
        if name == "run":
            p.add_argument("--targets", type=int, help="maximum new attempts")
            p.add_argument("--evaluations", type=int, help="maximum usable cadence by trial pairs")
            p.add_argument("--seconds", type=float, help="check elapsed seconds before each target")
            p.add_argument(
                "--reserve-mib", type=int, default=64, help="free disk reserve (default 64)"
            )
        if name == "status":
            p.add_argument("--target", help="show one exact target and its fitted trials")
        if name == "accept":
            p.add_argument("--bundle", required=True, type=Path, help="returned directory")


def dispatch(args: argparse.Namespace) -> Document:
    if args.action == "prepare":
        with staged_directory(args.out) as folder:
            plan = prepare(args.source, folder)
        return dict(request=plan.id, targets=len(plan.tasks))
    request = load(args.source)
    if args.action == "estimate":
        return estimate(request)
    if args.action in ("status", "export") and not args.store.is_file():
        raise CaseError("Choose an existing job store.")
    with store(args.store) as db:
        if args.action == "run":
            return execute(
                db, request, Budget(args.targets, args.evaluations, args.seconds, args.reserve_mib)
            )
        if args.action == "status":
            return inspect_job(db, request, args.target)
        if args.action == "export":
            with staged_directory(args.out) as folder:
                return dict(request=request.id, targets=export_results(db, request, folder))
        added = accept(db, request, args.bundle)
        return dict(request=request.id, targets=len(request.tasks), added=added)


def _preview(rows: list[Document]) -> list[Document]:
    if len(rows) > 10:
        print(f"Showing 10 of {len(rows)}. Use --json for all targets.")
        return rows[:10]
    return rows


def summary(action: str, data: Document) -> None:
    print(f"Request {data['request']}")
    total = data["targets"]
    count = f"{total} target" if total == 1 else f"{total} targets"
    if action == "estimate":
        print(f"{count}   {data['usable']} usable of {data['cadences']} cadences")
        print(f"{data['trials']} trials   {data['evaluations']} evaluations   0 pixel targets")
        print(f"Request {data['request_bytes']} bytes")
        print(
            f"Projected compute {data['projected_s']:.4f} s"
            f"   results ~{data['projected_bytes']} bytes"
        )
        for r in _preview(data["items"]):
            print(f"  {r['projected_s']:9.4f} s   {r['trials']:3} trials   {r['target']}")
    elif action in ("status", "run"):
        print(
            f"{data['verified']}/{total} verified   {data['failed']} failed   "
            f"{data['remaining_evaluations']} evaluations remaining"
        )
        if action == "run":
            print(f"{data['added']} new   {data['elapsed_s']:.4f} s elapsed")
        priority = {"failed": 0, "pending": 1, "verified": 2}
        for row in _preview(sorted(data["items"], key=lambda r: priority[r["state"]])):
            print(f"{row['state']:<10} {row['key'][:10]}   {row['target']}")
            if "reason" in row:
                print(f"  {row['reason']}")
            if "outcome" in row:
                print(
                    f"  {row['outcome']}   {row['elapsed_s']:.4f} s   {row['result_bytes']} bytes"
                )
        if data.get("stopped"):
            print(f"Paused at {data['stopped']}. Resume with jobs run and a fresh budget.")
        if data["failed"]:
            print("Check inputs and store before retrying jobs run.")
        elif action == "status" and data["verified"] != total:
            print("Resume pending targets with jobs run.")
        if data["detail"]:
            result = data["detail"]["record"]["result"]
            for i, t in enumerate(result["trials"]):
                score = t["score"] if t["score"] is not None else "unavailable"
                flag = "*" if i in result["best_indices"] else " "
                print(f"{flag} epoch {t['epoch']} d   period {t['period_days']} d   score {score}")
    else:
        print(f"{action}   {count}")
        if action == "accept":
            print(f"{data['added']} new   {total - data['added']} already verified")


def run(args: argparse.Namespace) -> int:
    try:
        data = dispatch(args)
        if args.json:
            print(encode(data))
        else:
            summary(args.action, data)
        return 1 if data.get("failed") or data.get("stopped") else 0
    except KeyboardInterrupt:
        print("Interrupted. Check jobs status before resuming.", file=sys.stderr)
        return 130
    except CaseError as error:
        print(f"Job error: {error}", file=sys.stderr)
    except FileExistsError:
        print("Choose a new output directory.", file=sys.stderr)
    except (OSError, ArithmeticError, sqlite3.Error, ValueError, RecursionError) as error:
        print(
            f"Job unavailable ({type(error).__name__}). Check inputs, storage and permissions.",
            file=sys.stderr,
        )
    return 2
