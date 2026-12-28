"""Local observing studies. Keep forecasts and their sequential returns immutable."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from . import dynamics_cli, follow_cli, joint_cli, light_cli, night_cli
from .desk_archive import binary
from .desk_review import LIMIT, attachments, bundle, download, put, read, table_name, upload
from .evidence import CaseError, Document, decode, digest, read_input, text
from .folio_case import MAX_RESULT, packed, read_file
from .storage import check_directory, staged_directory, write_private

VIEWS = {
    "forecast": {"night/1": "night"},
    "campaign": {"follow/1": "freeze", "archive/1": "archive"},
    "instruments": {"joint/1": "joint"},
    "timing": {"timing/1": "timing", "variations/1": "dynamics", "binary/1": "dynamics"},
    "orbital": {"orbit/1": "light", "profiles/1": "light"},
}


def tables(value: object) -> set[str]:
    """All science readers in this family take external tables via a table field."""
    if isinstance(value, dict):
        refs = {text(value["table"], "table", 100)} if "table" in value else set()
        for child in value.values():
            refs.update(tables(child))
        return refs
    result: set[str] = set()
    if isinstance(value, list):
        for item in value:
            result.update(tables(item))
    return result


def supplied(root: Path, data: Document) -> Path:
    root.mkdir(mode=0o700)
    path = upload(root, "input.json", data["file"])
    names = tables(read(path))
    if names or data.get("files"):
        attachments(root, data.get("files", []), names)
    return path


def example(root: Path, page: str, choice: str) -> Path:
    from . import demo_dynamics, demo_follow, demo_joint, demo_light, demo_night

    if page == "forecast" and choice in ("plan", "civil"):
        demo_night.prepare(root)
        if choice == "civil":
            plan = read(root / "plan.json")
            site: Document = dict(
                plan["sites"][0],
                zone="America/New_York",
                lon=-74,
                lat=40.7,
                height_m=10,
                name="Eastern",
                slots=[],
                max_visit_min=240,
                instrument=None,
            )
            model = plan["models"][0]
            model["cycles"] = [0]
            model["solution"]["epoch"] = "2461345.74"
            plan.update(sites=[site], models=[model], before_min=100)
            put(root / "civil.json", plan)
    elif (page == "campaign" and choice in ("campaign", "archive")) or (
        page == "timing" and choice in ("timing", "offset")
    ):
        demo_follow.prepare(root)
    elif page == "instruments" and choice in ("combined", "gap", "colour", "eccentric"):
        demo_joint.example(root)
    elif page == "timing" and choice in ("pair", "binary"):
        demo_dynamics.example(root)
        if choice == "pair":
            choice = "timing"
    elif page == "orbital" and choice in ("phase", "profiles", "binary", "twins"):
        demo_light.example(root)
    else:
        raise CaseError("Select a simulation for this observing task.")
    return root / (choice + ".json")


def _follow(
    mode: str, path: Path, out: Path, previous: Path | None = None, expect: str | None = None
) -> Document:
    args = argparse.Namespace(action=mode, input=path, output=out)
    if previous is not None:
        args.forecast, args.expect = previous, expect
    return follow_cli.perform(args)


def build(folder: Path, meta: Document, data: Document) -> None:
    src = folder / "input"
    page = meta["page"]
    plan = example(src, page, data["choice"]) if meta["example"] else supplied(src, data)
    spec = read(plan)
    mode = VIEWS[page].get(spec.get("format", ""))
    if not mode:
        raise CaseError("Check the study format for this destination.")
    out = folder / "original"
    meta.update(study=spec["format"], origin=spec["kind"])
    if mode == "night":
        case = None
        expected = None
        if data.get("case"):
            from .desk_handoff import verify_copy

            case = folder / "case"
            case.mkdir(mode=0o700)
            expected = text(data["expect"], "expected manifest digest", 64)
            verify_copy(case, binary(data["case"], LIMIT), expected)
        report = night_cli.calculate(read_input(plan), case, expected)
        raw = packed(report)
        out.mkdir(mode=0o700)
        write_private(out / "result.json", raw)
        receipt: Document = dict(result_sha256=digest(raw))
    elif mode in ("freeze", "archive", "timing"):
        receipt = _follow(mode, plan, out)
        if mode == "freeze" and meta["example"]:
            from .demo_follow import returns

            returns(src, out)
    else:
        runner = {
            "joint": joint_cli.perform,
            "dynamics": dynamics_cli.perform,
            "light": light_cli.perform,
        }[mode]
        receipt = runner(plan, out)
    receipt["tables"] = {name: digest(read_input(src / name)) for name in tables(spec)}
    put(out / "receipt.json", receipt)


def verified(folder: Path) -> Document:
    check_directory(folder)
    raw = read_file(folder / "result.json", MAX_RESULT)
    receipt = read(folder / "receipt.json")
    if digest(raw) != receipt["result_sha256"]:
        raise CaseError("Result differs from the saved receipt.")
    report: Document = decode(raw)
    signature = report.get("forecast")
    if signature and (
        signature != receipt.get("forecast")
        or digest(read_file(folder / "forecast.json", MAX_RESULT)) != signature
    ):
        raise CaseError("Saved forecast differs from its receipt.")
    return report


def latest(folder: Path) -> tuple[Path, Document]:
    path = folder / "original"
    current = verified(path)
    # Require a contiguous chain, even after an interrupted submission.
    steps = sorted(folder.glob("return-*"))
    for i, step in enumerate(steps, 1):
        if step.name != f"return-{i:03d}" or not current.get("forecast"):
            raise CaseError("Check the sequence of observation returns.")
        check_directory(step)
        path = step / "record"
        child = verified(path)
        if child["parent"] != current["forecast"]:
            raise CaseError("Return belongs to a different forecast.")
        current = child
    return path, current


def append(folder: Path, parent: Path, origin: Document, data: Document, demo: bool) -> Document:
    key = origin["forecast"]
    if data.get("expect") != key:
        raise CaseError("Check the latest forecast receipt before adding an observation.")
    with staged_directory(folder / f"return-{len(origin['history']) + 1:03d}") as step:
        step.mkdir(mode=0o700)
        if demo:
            label = data["choice"]
            if label not in ("partial", "quiet", "cloud", "blue", "detected", "image", "noisy"):
                raise CaseError("Choose a simulated outcome.")
            path = folder / "input" / ("return-" + label + ".json")
            if label == "noisy":
                obj = read(folder / "input" / "return-quiet.json")
                obj["measurement"]["white_ppm"] = 20000
                obj["note"] = "Simulated low precision"
            else:
                obj = read(path)
            # Only simulated forms are bound here. Real returns carry their own receipt.
            obj["forecast"] = key
            path = step / "input.json"
            put(path, obj)
            for name in tables(obj):
                write_private(step / name, read_input(folder / "input" / name))
        else:
            path = supplied(step / "input", data)
        out = step / "record"
        put(out / "receipt.json", _follow("record", path, out, parent, key))
        result = verified(out)
    return result


def compare(folder: Path, report: Document, data: Document, demo: bool) -> Document:
    """Evaluate an alternative without replacing the accepted fit or its inputs."""
    from .evidence import integer
    from .night_clock import compare as compare_times

    src = folder / "input"
    op = data["op"]
    with TemporaryDirectory() as temp:
        root = Path(temp)
        path = root / "input.json"
        out = root / "result"
        if op == "later" and report["format"] == "night-result/1":
            raw = read_input(src / "later.json") if demo else binary(data["file"], LIMIT)
            return dict(later=compare_times(report["windows"], decode(raw)), sha256=digest(raw))
        if op == "benchmark" and report.get("forecast"):
            original = folder / "original"
            key = verified(original)["forecast"]
            if demo:
                case = data["choice"]
                if case not in ("low", "reference", "equal", "poor"):
                    raise CaseError("Select a benchmark population.")
                path = src / ("cases-" + case + ".json")
            else:
                path = upload(root, "input.json", data["file"])
                if data.get("expect") != key:
                    raise CaseError("Benchmark the original, independently saved forecast.")
            _follow("replay", path, out, original, key)
            return read(out / "result.json")
        plan = report["plan"]
        sources = read(folder / "original" / "receipt.json")["tables"]
        for name in tables(plan):
            if not table_name(name) or digest(read_input(src / name)) != sources.get(name):
                raise CaseError("Stored table differs from the source used in this fit.")
        if op == "exclude" and plan["format"] == "joint/1":
            index = integer(data["index"], "instrument", -1, len(plan["instruments"]) - 1)
            plan["instruments"] = [
                v for i, v in enumerate(plan["instruments"]) if index != -1 and index != i
            ]
            runner = joint_cli.perform
        elif op == "omit" and plan["format"] == "variations/1":
            planet = plan["planets"][integer(data["index"], "planet", 0, len(plan["planets"]) - 1)]
            events = planet["events"]
            events.pop(integer(data["row"], "event", 0, len(events) - 1))
            runner = dynamics_cli.perform
        elif op in ("alias", "sparse") and plan["format"] == "orbit/1":
            if op == "alias":
                plan["rotation_days"] = plan["period_days"]
            else:
                from .evidence import Observation

                obs = Observation.parse(read_input(src / plan["table"]))
                rows = sorted(set(obs.samples) - set(plan["mask"]))
                plan["mask"] += rows[28:]
            runner = light_cli.perform
        else:
            raise CaseError("Choose a comparison for this study.")
        put(path, plan)
        for name in tables(plan):
            write_private(root / name, read_input(src / name))
        runner(path, out)
        return read(out / "result.json")


def run(folder: Path, meta: Document, data: Document) -> Document:
    op = data["op"]
    if op == "start":
        build(folder, meta, data)
    path, report = latest(folder)
    if op == "record" and report.get("forecast"):
        report = append(folder, path, report, data, meta["example"])
    elif op == "forecast-copy" and report.get("forecast"):
        return bundle("forecast.zip", path, ["forecast.json", "receipt.json", "result.json"])
    elif op == "save-result":
        return download("observing-result.json", (path / "result.json").read_bytes())
    elif op == "original":
        return verified(folder / "original")
    elif op not in ("load", "start"):
        return compare(folder, report, data, meta["example"])
    return report
