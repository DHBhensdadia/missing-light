"""Local calibration and survey studies with identifiable experimental inputs."""

import sqlite3
from pathlib import Path

from . import demo_validation, desk_evaluation, desk_science, desk_transits
from .desk_archive import binary, pack
from .desk_cases import _bind, _files, _public, _record, _save, _study, _write
from .evidence import CaseError, Document, decode, digest, fields, integer, number, text
from .job_plan import fingerprint
from .storage import write_private


def _visits(
    db: sqlite3.Connection, root: Path, data: Document
) -> tuple[Document, Path | None, str]:
    if data.get("run"):
        item = desk_science.record(db, data["run"])
        if item["kind"] != "periodic":
            raise CaseError("Choose an original period search.")
        visits = []
        for i, sector in enumerate(item["result"]["sectors"]):
            visit, _ = desk_transits._visit(
                db, root, i, sector["revision"], item["params"].get("sigma"), sector["masked"]
            )
            visits.append(visit)
        return dict(item["params"]["grid"], sources=visits), None, item["id"]
    if data.get("example") is True:
        demo_validation.noise(root / "example")
        root = root / "example"
        return decode((root / "search.json").read_bytes()), root / "paired.json", ""
    spec = decode(binary(data["manifest"]))
    files = _files(data)
    if set(files) != {v["table"] for v in spec["sources"]}:
        raise CaseError("Select only the tables named in this search.")
    for i, v in enumerate(spec["sources"]):
        v["table"] = _bind(root, files, v["table"], i)
    priors = None
    if data.get("assumptions"):
        priors = root / "priors.json"
        write_private(priors, binary(data["assumptions"]))
    return spec, priors, ""


def _alarm(db: sqlite3.Connection, root: Path, data: Document) -> Document:
    from . import reliability_fit, reliability_search

    source = (
        {"run"}
        if data.get("run")
        else {"example"}
        if data.get("example") is True
        else {"manifest", "files"}
    )
    settings = {"range", "threshold", "blocks", "seed"}
    if data["operation"] == "alarm":
        settings.update({"branches", "trials"})
    else:
        settings.update({"clock", "tau"})
        if "manifest" in source:
            settings.add("assumptions")
    fields(data, {"operation"} | source | (settings & data.keys()))
    spec, priors, parent = _visits(db, root, data)
    if data.get("range") is not None:
        spec["period_days"] = data["range"]
    if data.get("threshold") is not None:
        spec["threshold"] = number(data["threshold"], "threshold")
    folder = root / "example" if not parent and data.get("example") is True else root
    path = _write(folder, "checked.json", spec)
    seed = integer(data.get("seed", 928), "seed")
    blocks = data.get("blocks", [4, 12])
    if not isinstance(blocks, list):
        raise CaseError("Use a list of block lengths.")
    mode = "search" if data["operation"] == "alarm" else "fit"
    if mode == "search":
        d = reliability_search.calibrate(
            path,
            data.get("branches", list(reliability_search.BRANCHES)),
            integer(data.get("trials", 39), "trials", 1, 999),
            blocks,
            seed,
        )
    else:
        clock = data.get("clock", ["2457001", "3.2", "2.7"] if data.get("example") else [])
        if (
            not isinstance(clock, list)
            or len(clock) != 3
            or not all(isinstance(v, str) for v in clock)
        ):
            raise CaseError("Give epoch, period and duration.")
        d = reliability_fit.audit(
            path,
            clock,
            number(data.get("tau", 10), "correlation scale"),
            blocks,
            seed,
            priors,
            "searched" if parent else "unknown",
        )
    grid = {k: v for k, v in spec.items() if k != "sources"}
    identity = fingerprint(
        [
            spec,
            [digest((folder / v["table"]).read_bytes()) for v in spec["sources"]],
            seed,
            blocks,
            d.get("branches"),
            d.get("requested_trials"),
            d.get("clock"),
            d.get("assumptions"),
            data.get("tau"),
            desk_science.environment(),
        ]
    )
    report = dict(
        version="reliability/1",
        mode=mode,
        **d,
        grid=grid,
        experiment=identity,
        source_count=len(spec["sources"]),
        mask_count=sum(len(v["mask"]) for v in spec["sources"]),
    )
    return _save(db, data["operation"], parent, d["target"] + " · " + identity[:10], data, report)


def _recovery(root: Path, data: Document) -> Document:
    from .recovery import analyze

    fields(
        data,
        {"operation", "example"}
        if data.get("example") is True
        else {"operation", "manifest", "files"},
    )
    if data.get("example") is True:
        demo_validation.sensitivity(root / "star")
        path = root / "star/plan.json"
    else:
        spec = decode(binary(data["manifest"]))
        files = _files(data)
        name = text(spec["study"], "pixel study", 240)
        if name not in files or "/" in name or "\\" in name:
            raise CaseError("Attach the named pixel study and matching FITS files.")
        pixel = decode(binary(files[name]))
        if set(files) != {name, *(pixel[k] for k in ("pixels", "light") if pixel[k] is not None)}:
            raise CaseError("Select only the pixel study and its named files.")
        spec["study"] = _study(root, pixel, files).name
        path = _write(root, "plan.json", spec)
    return analyze(path)


def _survey(root: Path, data: Document) -> Document:
    from .population_cli import perform

    if data.get("example") is True:
        fields(data, {"operation", "example"} | ({"stress"} & data.keys()))
        demo_validation.survey(root / "population")
        spec = decode((root / "population/study.json").read_bytes())
        if data.get("stress"):
            spec["groups"][0]["recovery"][2:4] = [None, [0, 12]]
            spec["title"] += " · Missing calibration"
        path = _write(root, "survey.json", spec)
    else:
        fields(data, {"operation", "file"})
        path = root / "survey.json"
        write_private(path, binary(data["file"]))
    perform(path, root / "survey")
    record: Document = decode((root / "survey/result.json").read_bytes())
    return record


def _previous(db: sqlite3.Connection, study: str) -> int:
    return int(
        db.execute(
            "SELECT count(*) FROM diagnostics WHERE kind='grade' AND label=?", (study,)
        ).fetchone()[0]
    )


def _score(db: sqlite3.Connection, root: Path, data: Document) -> Document:
    from . import reliability_score

    if data["operation"] == "lock":
        example = data.get("example") is True
        fields(data, {"operation", "example"} if example else {"operation", "file"})
        if example:
            demo_validation.noise(root / "example")
            raw = (root / "example/predictions.json").read_bytes()
        else:
            raw = binary(data["file"])
        predictions = decode(raw)
        cases = reliability_score._predictions(predictions)
        info = dict(
            study=predictions["study"],
            method=predictions["method"],
            count=len(cases),
            prior_scores=_previous(db, predictions["study"]),
            sha256=digest(raw),
            example=example,
        )
        return _save(db, "predictions", "", info["study"], dict(file=pack(raw)), info)
    item = _record(db, data["parent"])
    if item["kind"] != "predictions":
        raise CaseError("Freeze the prediction file first.")
    first = root / "predictions.json"
    write_private(first, binary(item["inputs"]["file"]))
    if item["result"]["example"]:
        demo_validation.noise(root / "example")
        later = root / "example/answers.json"
    else:
        later = root / "answers.json"
        write_private(later, binary(data["file"]))
    result = reliability_score.score(first, later)
    return _save(
        db,
        "grade",
        item["id"],
        item["label"],
        dict(answer_sha256=digest(later.read_bytes())),
        dict(
            version="reliability/1",
            mode="score",
            prior_scores=_previous(db, item["label"]),
            **result,
        ),
    )


def execute(db: sqlite3.Connection, root: Path, data: Document) -> Document:
    action = data["operation"]
    if action == "cohort":
        item = desk_evaluation.cohort(db, root, data)
    elif action in ("seal", "compare", "inject"):
        item = desk_evaluation.trials(db, root, data)
    elif action in ("lock", "grade"):
        item = _score(db, root, data)
    elif action in ("alarm", "interval"):
        item = _alarm(db, root, data)
    elif action == "sensitivity":
        result = _recovery(root, data)
        item = _save(db, action, "", str(result["draws"]) + " injections", data, result)
    elif action == "survey":
        result = _survey(root, data)
        item = _save(db, action, "", result["plan"]["title"], data, result)
    else:
        raise CaseError("Choose a validation task.")
    return _public(item)
