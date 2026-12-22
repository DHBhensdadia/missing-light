"""Terminal access to a local investigation."""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from .evidence import CaseError, Document, decode, encode, read_input
from .investigation import Case
from .journal import Entry
from .measurement import BANDS, Window


def configure(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("path", type=Path, help="local case file, e.g. star.sqlite")
    actions = parser.add_subparsers(dest="action", required=True)

    def command(name: str, summary: str, *, write: bool = True) -> argparse.ArgumentParser:
        action = actions.add_parser(name, help=summary, description=summary, allow_abbrev=False)
        if write:
            action.add_argument("--by", required=True, help="investigator or worker name")
        action.add_argument(
            "--json", action="store_true", help="emit complete machine-readable data"
        )
        return action

    init = command("init", "create a new investigation")
    init.add_argument("--question", required=True)
    revise = command("revise", "save a selection or branch from a revision")
    revise.add_argument("--reason", required=True)
    revise.add_argument("--base", type=int, help="parent revision ID after the first selection")
    revise.add_argument("--input", type=Path, help="prepared observation JSON")
    revise.add_argument("--exclude", action="append", metavar="CADENCE=REASON", default=[])
    revise.add_argument("--restore", action="append", type=int, metavar="CADENCE")
    revise.add_argument("--signals", type=Path, help="replacement list of hypotheses in JSON")
    plan = command("plan", "freeze a loss measurement on one revision")
    plan.add_argument("--revision", required=True, type=int)
    plan.add_argument(
        "--center", required=True, help="decimal day offset from the product reference"
    )
    plan.add_argument("--duration-hours", required=True, help="positive decimal hours")
    plan.add_argument("--seed", required=True, type=int)
    plan.add_argument("--minimum", type=int, default=10, help="samples per band (default 10)")
    plan.add_argument("--draws", type=int, default=128, help="within-band resamples (default 128)")
    plan.add_argument("--atol-ppm", type=float, default=1e-6)
    plan.add_argument("--rtol", type=float, default=1e-12)
    for name, summary in [
        ("execute", "finish a plan or return its saved result"),
        ("replay", "recompute and compare against the original"),
    ]:
        command(name, summary).add_argument("run", type=int, help="plan ID")
    note = command("note", "annotate a cadence, run or both")
    note.add_argument("--revision", required=True, type=int)
    note.add_argument("--cadence", type=int)
    note.add_argument("--run", type=int)
    note.add_argument("--text", required=True)
    review = command("review", "record or revise a judgement on a result")
    review.add_argument("run", type=int, help="plan ID")
    review.add_argument("--field", choices=("fit", "host", "label"), required=True)
    review.add_argument("--value", required=True)
    review.add_argument("--reason", required=True)
    review.add_argument("--supersedes", type=int, help="previous review ID for this field")
    command("check", "check storage, history and all referenced inputs", write=False)
    command("history", "list entries oldest first", write=False)
    show = command("show", "inspect an entry or a sample on a revision", write=False)
    show.add_argument("entry", type=int)
    show.add_argument("--cadence", type=int)
    diff = command("compare", "compare two revisions", write=False)
    diff.add_argument("before", type=int)
    diff.add_argument("after", type=int)


def _exclude(args: list[str]) -> dict[int, str]:
    result = {}
    for item in args:
        left, sep, right = item.partition("=")
        try:
            cadence = int(left)
        except ValueError as error:
            raise CaseError("Use --exclude CADENCE=REASON.") from error
        if not sep or cadence in result:
            raise CaseError("Supply each exclusion once as CADENCE=REASON.")
        result[cadence] = right
    return result


def _hypotheses(path: Path) -> list[Document]:
    items = decode(read_input(path))
    if not isinstance(items, list):
        raise CaseError("Supply a list of proposed signals.")
    return items


def _write(case: Case, args: argparse.Namespace) -> Entry:
    by = args.by
    match args.action:
        case "init":
            return case.create(args.question, by)
        case "revise":
            return case.revise(
                args.reason,
                by,
                base=args.base,
                raw=read_input(args.input) if args.input else None,
                exclude=_exclude(args.exclude),
                restore=args.restore,
                hypotheses=_hypotheses(args.signals) if args.signals else None,
            )
        case "plan":
            window = Window(
                args.center,
                args.duration_hours,
                args.seed,
                args.minimum,
                args.draws,
                args.atol_ppm,
                args.rtol,
            )
            return case.plan(args.revision, window, by)
        case "execute":
            return case.execute(args.run, by)
        case "replay":
            return case.replay(args.run, by)
        case "note":
            return case.note(args.revision, args.text, by, cadence=args.cadence, run=args.run)
        case "review":
            return case.review(
                args.run, args.field, args.value, args.reason, by, supersedes=args.supersedes
            )
        case _:
            raise AssertionError(args.action)


def _describe(kind: str, d: Document) -> str:
    match kind:
        case "case":
            return str(d["question"])
        case "revision":
            parent = f"from #{d['base']}" if d["base"] else "initial"
            return f"{parent}  {len(d['mask'])} masked  {d['reason']}"
        case "note":
            anchor = f"revision #{d['revision']}"
            if d["cadence"] is not None:
                anchor += f"  cadence {d['cadence']}"
            if d["run"] is not None:
                anchor += f"  run #{d['run']}"
            return f"{anchor}  {d['text']}"
        case "review":
            link = f"  replaces #{d['supersedes']}" if d["supersedes"] else ""
            return f"run #{d['run']}{link}  {d['field']} = {d['value']}  {d['reason']}"
        case "plan":
            p = d["parameters"]
            return (
                f"revision #{d['revision']}  center {p['center']} d  "
                f"duration {p['duration_hours']} h"
            )
        case _:
            out = d["output"]
            counts = "/".join(str(out["counts"][band]) for band in BANDS)
            value = out["status"].replace("_", " ")
            if "loss_ppm" in out:
                value = f"{out['loss_ppm']:.6f} ppm"
                if out["resampling"] != "complete":
                    value += "  spread unavailable"
            status = ""
            if kind == "replay":
                status = "  MATCH" if d["comparison"]["passed"] else "  MISMATCH"
            if d["environment_changes"]:
                status += "  environment changed"
            return f"run #{d['run']}  revision #{d['revision']}  {counts}  {value}{status}"


def _line(entry: Entry) -> str:
    summary = _describe(entry.kind, entry.data)
    if len(summary) > 118:
        summary = summary[:115] + "..."
    return f"#{entry.id:<4} {entry.utc[:19]}Z  {entry.kind:<8}  {entry.by}  {summary}"


def _comparison(detail: Document) -> str:
    lines = []
    for i, side in enumerate(("before", "after")):
        lines.append(f"Revision #{detail[side]}  {detail['reasons'][i]}")
        if not detail["same_input"]:
            lines.append(f"  Input  {detail['inputs'][i]}")
            lines.append(f"  Mask   {encode(detail['mask'][side])}")
        for signal in detail["signals"].get(side, []):
            lines.append(
                f"  {signal['name']}  {signal['period_days']} d  "
                f"host {signal['host'] or 'unknown'}  events {signal['events']}"
            )
        for run in detail["findings"][side]:
            p = run["parameters"]
            state = "pending"
            if run["result"]:
                value = run["loss_ppm"]
                label = f"{value:.6f} ppm" if value is not None else run["status"].replace("_", " ")
                state = f"result #{run['result']}  {label}"
            lines.append(f"  Run #{run['run']}  {p['center']} d  {p['duration_hours']} h  {state}")
            for field, review in run["reviews"].items():
                lines.append(
                    f"    #{review['id']}  {field} = {review['value']}  {review['reason']}"
                )
    if detail["same_input"]:
        lines.append("Same input  /  changed exclusions")
        for key, change in sorted(detail["mask"].items(), key=lambda pair: int(pair[0])):
            lines.append(
                f"  {key}  {change['before'] or 'unmasked'} -> {change['after'] or 'unmasked'}"
            )
        if not detail["mask"]:
            lines.append("  None")
    else:
        lines.append("Different inputs. Cadences are local to each table.")
        for key, diff in detail["metadata"].items():
            lines.append(f"  {key}  {diff['before']} -> {diff['after']}")
    return "\n".join(lines)


def run(args: argparse.Namespace) -> int:
    case = Case(args.path)
    try:
        if args.action == "check":
            report = case.check()
            print(
                encode(report)
                if args.json
                else f"OK  {report['case_id']}  {report['entries']} entries  "
                f"input snapshots {report['snapshots']}"
            )
        elif args.action == "history":
            entries = case.history()
            print(
                encode([asdict(e) for e in entries])
                if args.json
                else "\n".join(_line(e) for e in entries)
            )
        elif args.action in ("compare", "show"):
            detail = (
                case.show(args.entry, args.cadence)
                if args.action == "show"
                else case.compare(args.before, args.after)
            )
            if args.json:
                print(encode(detail))
            elif args.action == "compare":
                print(_comparison(detail))
            else:
                print(json.dumps(detail, indent=2, ensure_ascii=False))
        else:
            entry = _write(case, args)
            print(encode(asdict(entry)) if args.json else _line(entry))
            if entry.kind == "replay" and not entry.data["comparison"]["passed"]:
                if not args.json:
                    print(f"Inspect show {entry.id} for the differences.")
                return 1
    except CaseError as error:
        print(f"Case error: {error}", file=sys.stderr)
        return 2
    except (ImportError, OSError) as error:
        print(
            f"Cannot complete the operation ({type(error).__name__}). "
            "Check file access and run missing-light doctor.",
            file=sys.stderr,
        )
        return 2
    return 0
