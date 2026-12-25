"""Fit on development systems, then open an independent labelled or unlabelled sample."""

import argparse
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .class_models import Checkpoint

from .evidence import CaseError, Document, decode, digest, encode, fields, read_input, text
from .inspection import render_view


def configure(parser: argparse.ArgumentParser) -> None:
    modes = parser.add_subparsers(dest="action", required=True)
    project = modes.add_parser("project", help="extract features from contacts/1")
    project.add_argument("input", type=Path)
    build = modes.add_parser("fit", help="fit training and independent calibration samples")
    build.add_argument("input", type=Path)
    build.add_argument("--save", type=Path, required=True)
    build.add_argument("--json", action="store_true")
    test = modes.add_parser("score", help="classify new systems with a frozen model")
    test.add_argument("model", type=Path)
    test.add_argument("input", type=Path)
    test.add_argument("--html", type=Path)
    test.add_argument("--json", action="store_true")


def development(raw: bytes) -> tuple[Document, set[str]]:
    from .class_inputs import identities, records, settings

    data = fields(
        decode(raw), {"train", "calibrate", "seed", "capacity", "threshold", "priors", "source"}
    )
    settings(data)
    text(data["source"], "training source")
    train = records(data["train"])
    cal = records(data["calibrate"])
    trained = identities(train)
    calibrated = identities(cal)
    if trained & calibrated:
        raise CaseError("Training and calibration share a signal, system or measurement.")
    data.update(train=train, calibrate=cal)
    return data, trained | calibrated


def fit(path: Path) -> Document:
    return fit_bytes(read_input(path))


def fit_bytes(raw: bytes, checkpoint: "Checkpoint | None" = None) -> Document:
    from .class_inputs import TASKS
    from .class_models import fit_task

    data, excluded = development(raw)
    train, cal = data["train"], data["calibrate"]
    methods = {task: fit_task(task, train, cal, data, checkpoint) for task in TASKS}
    if not any(m["arms"] for m in methods.values()):
        raise CaseError("Insufficient independent training and calibration labels for every task.")
    payload = dict(
        version="classifier/1",
        development=digest(raw),
        source=data["source"],
        seed=data["seed"],
        capacity=data["capacity"],
        threshold=data["threshold"],
        priors=data["priors"],
        trained=len(train),
        calibrated=len(cal),
        exclusions=sorted(excluded),
        tasks=methods,
    )
    if len(encode(payload)) > 8_000_000:
        raise CaseError("Reduce the development sample or linked identities.")
    return dict(model=payload, checksum=digest(encode(payload).encode()))


def score(path: Path, model_path: Path) -> Document:
    return score_bytes(read_input(path), read_input(model_path))


def score_bytes(raw: bytes, model_raw: bytes) -> Document:
    from .class_inputs import ARMS, TASKS, identities, records, settings
    from .class_metrics import evaluate

    wrapper = fields(decode(model_raw), {"model", "checksum"})
    model = wrapper["model"]
    if (
        not isinstance(model, dict)
        or model.get("version") != "classifier/1"
        or (wrapper["checksum"] != digest(encode(model).encode()))
    ):
        raise CaseError("The saved model failed its version or checksum check.")
    settings(model)
    sample = fields(decode(raw), {"source", "records"})
    source = text(sample["source"], "sample source")
    signals = records(sample["records"])
    if identities(signals).intersection(model["exclusions"]):
        raise CaseError("Scoring overlaps a development signal, system or measurement.")
    tasks = {}
    for name in TASKS:
        spec = model["tasks"][name]
        summary = {k: v for k, v in spec.items() if k != "arms"}
        summary["temperatures"] = {k: a["temperature"] for k, a in spec["arms"].items()}
        summary["methods"] = {
            arm: evaluate(spec, arm, signals, model)
            for arm in (ARMS if spec["arms"] else ("unavailable",))
        }
        tasks[name] = summary
    return dict(
        version="classification/1",
        model=wrapper["checksum"],
        training=model["source"],
        sample=digest(raw),
        source=source,
        capacity=model["capacity"],
        threshold=model["threshold"],
        records=signals,
        tasks=tasks,
    )


def run(args: argparse.Namespace) -> int:
    from .class_inputs import contacts

    try:
        if args.action == "project":
            print(encode(contacts(args.input)))
            return 0
        build = args.action == "fit"
        output = args.save if build else args.html
        suffix = ".json" if build else ".html"
        if output and (output.exists() or output.suffix.lower() != suffix):
            raise CaseError(f"Choose a new {suffix} file.")
        if build:
            wrapper = fit(args.input)
            with output.open("x", encoding="utf-8", newline="\n") as file:
                file.write(encode(wrapper) + "\n")
            data = wrapper["model"]
            if args.json:
                print(encode(wrapper))
            else:
                print(
                    data["trained"], "training records ·", data["calibrated"], "calibration records"
                )
                for name, task in data["tasks"].items():
                    print(name, task.get("reason", "calibrated"))
        else:
            result = score(args.input, args.model)
            if output:
                page = render_view(result, "classify")
                with output.open("x", encoding="utf-8", newline="\n") as file:
                    file.write(page)
            if args.json:
                print(encode(result))
            else:
                for task, entry in result["tasks"].items():
                    if "reason" in entry:
                        print(task, entry["reason"])
                        continue
                    metrics = entry["methods"]["natural"]
                    print(task, metrics["scored"], "scored ·", metrics["abstained"], "abstained")
                print("Natural weights. Use --html or --json for predictions and comparisons.")
        return 0
    except CaseError as exc:
        reason = str(exc)
    except (
        OSError,
        ImportError,
        ValueError,
        TypeError,
        ArithmeticError,
        Warning,
        LookupError,
        AttributeError,
        RuntimeError,
    ) as exc:
        reason = f"Check the classifier inputs ({type(exc).__name__})."
    if getattr(args, "json", False):
        print(encode(dict(version="classification/1", status="failed", reason=reason)))
    else:
        print("Classification failed.", reason, file=sys.stderr)
    return 2
