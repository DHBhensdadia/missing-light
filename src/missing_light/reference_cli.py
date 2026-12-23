"""Human summaries and machine-readable views of private evaluation evidence."""

import argparse
import sys
from dataclasses import asdict
from pathlib import Path
from textwrap import fill

from .evaluation import evaluate
from .evidence import CaseError, Document, decode, encode, read_input
from .partitions import audit, partition, project, verify_tables
from .reference import Collection, star
from .toi import import_toi


def configure(parser: argparse.ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="action", required=True)

    def action(name: str, summary: str) -> argparse.ArgumentParser:
        command = actions.add_parser(name, help=summary, description=summary, allow_abbrev=False)
        if name != "import-toi":
            command.add_argument("snapshot", type=Path, help="private reference JSON")
        if name not in ("project", "import-toi"):
            command.add_argument("--json", action="store_true", help="emit complete private report")
        return command

    build = action("import-toi", "convert a prepared TOI extract to reference JSON")
    build.add_argument("csv", type=Path)
    build.add_argument("--captured", required=True, help="YYYY-MM-DD")
    build.add_argument("--first-blind-sector", required=True, type=int)
    inspect = action("inspect", "trace a target and its competing claims")
    inspect.add_argument("target")
    split = action("split", "group observations and withhold later systems")
    split.add_argument("--audit", type=Path, help="check a previously saved split JSON")
    verify = action("verify", "check every prepared table for duplicates and shared sources")
    verify.add_argument("tables", type=Path, help="directory of observation ID.json files")
    export = action("project", "emit only time, flux and quality from a verified input table")
    export.add_argument("observation")
    export.add_argument("table", type=Path)
    compare = action("compare", "score frozen alerts under both label rules")
    compare.add_argument("predictions", type=Path)
    compare.add_argument(
        "--tables", type=Path, help="repeat the numeric input audit before scoring"
    )


def _inspect(book: Collection, target: str) -> Document:
    items = []
    for signal in book.signals.values():
        if signal.target == target:
            items.append({**asdict(signal), "verdicts": signal.verdicts(book.as_of)})
    return {
        "target": target,
        "clock": book.clock,
        "as_of": book.as_of,
        "snapshot": book.fingerprint,
        "signals": items,
        "observations": [r.id for r in book.records.values() if r.target == target],
    }


def _report(args: argparse.Namespace) -> Document:
    if args.action == "import-toi":
        return import_toi(read_input(args.csv), args.captured, args.first_blind_sector)
    book = Collection.parse(read_input(args.snapshot))
    if args.action == "inspect":
        return _inspect(book, star(args.target))
    if args.action == "project":
        return project(book, args.observation, read_input(args.table))
    if args.action == "verify":
        return verify_tables(book, args.tables)
    if args.action == "compare":
        check = verify_tables(book, args.tables) if args.tables else None
        return {**evaluate(book, read_input(args.predictions)), "table_check": check}
    if args.audit:
        saved = decode(read_input(args.audit))
        if not isinstance(saved, dict) or saved.get("snapshot") != book.fingerprint:
            raise CaseError("Split and reference fingerprints differ.")
        result = audit(book, saved.get("assignments"))
        if result != saved or encode(result) != encode(saved):
            raise CaseError("The recorded group evidence has changed.")
        return result
    return partition(book)


def _summary(action: str, data: Document) -> None:
    print(f"Snapshot  {data['snapshot']}")
    if action == "inspect":
        print(f"{data['target']}  {data['clock']}  cutoff {data['as_of']}")
        if not data["signals"]:
            print("Unlabelled target")
        for item in data["signals"]:
            verdict = item["verdicts"]
            print(f"{item['id']}  {item['period_days']} d  epoch {item['epoch_bjd']}")
            print(
                f"  Agreement  {verdict['agreement']}    Latest  {verdict['latest']}".replace(
                    "_", " "
                )
            )
            for c in item["claims"]:
                mark = " [after cutoff]" if c["available"] > data["as_of"] else ""
                print(
                    f"  {c['available']}  {c['disposition']}  {c['host'] or 'host unknown'}{mark}"
                )
                print(
                    fill(
                        c["source"],
                        width=80,
                        initial_indent="    ",
                        subsequent_indent="    ",
                        break_long_words=False,
                        break_on_hyphens=False,
                    )
                )
    elif action == "verify":
        print(
            f"Verified {data['verified']} distinct tables  /  "
            f"{data['upstream_files']} declared upstream files"
        )
    elif action == "split":
        print("  ".join(f"{k} {n}" for k, n in data["counts"].items()))
        for group in data["groups"]:
            print(f"{group['role']:<12} {group['reason']}")
            print(
                fill(
                    ", ".join(group["members"]),
                    width=80,
                    initial_indent="    ",
                    subsequent_indent="    ",
                    break_long_words=False,
                    break_on_hyphens=False,
                )
            )
        if data["duplicate_tables"]:
            print("Duplicate tables found. Inspect duplicate_tables in --json.")
        if data["empty_roles"]:
            print("Empty roles  " + ", ".join(data["empty_roles"]))
    else:
        if data["table_check"] is None:
            print("Manifest only. Use --tables to check prepared data.")
        print(
            f"{data['role']}  {len(data['alerts'])} alerts  "
            f"{len(data['unrecovered'])} unrecovered reference windows"
        )
        for rule, m in data["policies"].items():
            accuracy = "n/a" if m["accuracy"] is None else f"{m['accuracy']:.2%}"
            print(f"{rule:<10}  scored {m['scored']}  accuracy {accuracy}")
            for reason, count in m["excluded"].items():
                print(f"  {reason}  {count}")
        for row in data["alerts"]:
            if row["agreement"] != row["latest"]:
                print(f"  {row['alert']}  {row['agreement']} -> {row['latest']}")


def run(args: argparse.Namespace) -> int:
    try:
        data = _report(args)
        if args.action in ("project", "import-toi") or args.json:
            print(encode(data))
        else:
            _summary(args.action, data)
        return 0
    except CaseError as error:
        print(f"Reference error: {error}", file=sys.stderr)
    except OSError as error:
        print(f"Cannot read reference input ({type(error).__name__}).", file=sys.stderr)
    return 2
