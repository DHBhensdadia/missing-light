"""Local, immutable evidence for aperture, field and host tests."""

import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory

from . import desk_archive as archive
from .desk_science import environment
from .evidence import CaseError, Document, decode, encode, fields, integer, number, text
from .job_plan import fingerprint
from .storage import write_private


def _setup(db: sqlite3.Connection) -> None:
    db.execute(
        "CREATE TABLE IF NOT EXISTS diagnostics(id TEXT PRIMARY KEY, stamp TEXT, kind TEXT, "
        "parent TEXT, label TEXT, inputs TEXT, engine TEXT, result TEXT)"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS disclosures(id INTEGER PRIMARY KEY, stamp TEXT, "
        "sector INTEGER, forecast TEXT, visit TEXT, simulated INTEGER)"
    )
    db.execute(
        "CREATE TABLE IF NOT EXISTS objections(id INTEGER PRIMARY KEY, stamp TEXT, run TEXT, "
        "hypothesis TEXT, body TEXT)"
    )


def _record(db: sqlite3.Connection, key: str) -> Document:
    row = db.execute("SELECT * FROM diagnostics WHERE id=?", (key,)).fetchone()
    if not row:
        raise CaseError("Choose a saved diagnostic from this workspace.")
    item = dict(row)
    for name in ("inputs", "result", "engine"):
        item[name] = decode(item[name])
    if (
        fingerprint(
            [item[k] for k in ("kind", "parent", "label", "inputs", "engine", "result", "stamp")]
        )
        != key
    ):
        raise CaseError("Diagnostic record changed. Restore the verified copy.")
    return item


def _save(
    db: sqlite3.Connection, kind: str, parent: str, label: str, inputs: Document, result: Document
) -> Document:
    env, stamp = environment(), archive.now()
    key = fingerprint([kind, parent, label, inputs, env, result, stamp])
    db.execute(
        "INSERT OR IGNORE INTO diagnostics VALUES(?,?,?,?,?,?,?,?)",
        (key, stamp, kind, parent, label, encode(inputs), encode(env), encode(result)),
    )
    return _record(db, key)


def _public(item: Document) -> Document:
    return {k: v for k, v in item.items() if k != "inputs"}


def _write(root: Path, name: str, data: object) -> Path:
    path = root / name
    write_private(path, encode(data))
    return path


def _bind(root: Path, files: Document, name: object, index: int) -> str:
    # Resolve only bytes selected in the browser. No manifest path reaches an OS API.
    ref = text(name, "attachment name", 240)
    if "/" in ref or "\\" in ref or ":" in ref or ref not in files:
        raise CaseError("Select every referenced attachment by its plain filename.")
    local = f"attachment-{index}"
    write_private(root / local, archive.binary(files[ref], 34 * 1024**2))
    return local


def _files(data: Document) -> Document:
    result: Document = {}
    for item in data["files"]:
        f = fields(item, {"name", "file"})
        name = text(f["name"], "attachment", 240)
        if name in result or len(result) >= 99:
            raise CaseError("Choose unique filenames and at most 99 attachments.")
        result[name] = f["file"]
    return result


def _example(kind: str) -> Document:
    from . import demo_fields

    with TemporaryDirectory() as folder:
        root = Path(folder) / "sample"
        if kind == "detectors":
            demo_fields.shared(root)
            name = "field.json"
        else:
            if kind not in ("localize", "missing", "unresolved", "moving", "detector"):
                raise CaseError("Choose a supported field example.")
            demo_fields.localization(root)
            name = ("moving" if kind == "detector" else kind) + ".json"
            if kind == "detector":
                from astropy.io import fits  # type: ignore[import-untyped]

                with fits.open(root / "crossing-tp.fits", mode="update", checksum=True) as hdus:
                    del hdus["APERTURE"].header["CRPIX1"]
        manifest = (root / name).read_bytes()
        config = decode(manifest)
        if kind == "detectors":
            names = {item[key] for item in config["series"] for key in ("table", "telemetry")}
        else:
            study = decode((root / config["study"]).read_bytes())
            names = {config["study"], study["pixels"], study["light"]}
        return dict(
            manifest=archive.pack(manifest),
            files=[dict(name=k, file=archive.pack((root / k).read_bytes())) for k in sorted(names)],
        )


def _study(root: Path, cfg: Document, files: Document) -> Path:
    # Replace all file references before handing control to the command-line loaders.
    for i, k in enumerate(("pixels", "light")):
        if cfg[k] is not None:
            cfg[k] = _bind(root, files, cfg[k], i)
    return _write(root, "stamp.json", cfg)


def _pixel_manifest(data: Document) -> tuple[Document, Document, Document | None]:
    cfg = decode(archive.binary(data["manifest"]))
    files = _files(data)
    position = None
    if "study" in cfg:
        position = cfg
        study = text(position["study"], "study attachment", 240)
        if study not in files:
            raise CaseError("Attach the pixel study JSON and its matching FITS files.")
        cfg = decode(archive.binary(files[study]))
    return cfg, files, position


def _plates(root: Path, data: Document, mask: list[int] | None = None) -> Document:
    from . import localize_cli, pixels_cli

    cfg, files, position = _pixel_manifest(data)
    path = _study(root, cfg, files)
    result = pixels_cli.analyze(path, allow_detector=True)
    info = result["info"]
    if mask is not None:
        size = info["nx"] * info["ny"]
        coords = []
        for value in mask:
            n = integer(value, "detector cell", 0, size - 1)
            coords.append([n % info["nx"], n // info["nx"]])
        if not coords or len(coords) > size:
            raise CaseError("Keep at least one pixel in the draft.")
        # Only compare the draft with Pipeline on exactly their common exposures.
        path = _write(root, "draft.json", dict(cfg, masks=[dict(name="Draft", pixels=coords)]))
        result = pixels_cli.analyze(path, allow_detector=True)
    location = None
    if position and info["coordinates"] is not None and mask is None:
        position["study"] = path.name
        location = localize_cli.analyze(_write(root, "location.json", position))
    return dict(pixels=result, localize=location)


def _field(root: Path, data: Document) -> Document:
    from .signals_cli import analyze

    cfg = decode(archive.binary(data["manifest"]))
    files = _files(data)
    for i, item in enumerate(cfg["series"]):
        for j, k in enumerate(("fits", "table", "telemetry")):
            if k in item and item[k] is not None:
                item[k] = _bind(root, files, item[k], 3 * i + j)
    return analyze(
        _write(root, "field.json", cfg), trials=integer(data.get("trials", 99), "trials", 39, 999)
    )


def _forecast(root: Path, data: Document) -> tuple[Document, Document]:
    from . import challenge_cli, demo_fields

    if data.get("example") is True:
        demo_fields.host(root / "training", training_only=True)
        raw = (root / "training" / "study.json").read_bytes()
    else:
        raw = archive.binary(data["file"])
    spec = decode(raw)
    if data.get("scenario") is not None:
        index = integer(data["scenario"], "scenario", 0, len(spec["scenarios"]) - 1)
        spec["scenarios"][index]["prior"] = number(data["prior"], "relative prior")
        raw = encode(spec).encode()
    write_private(root / "plan.json", raw)
    return dict(file=archive.pack(raw), example=data.get("example") is True), challenge_cli.analyze(
        root / "plan.json"
    )


def _access(
    db: sqlite3.Connection, sector: int, simulated: bool, parent: str, visit: str
) -> Document:
    # A sector already used anywhere in this workspace is never presented as new.
    stamp = archive.now()
    cursor = db.execute(
        "INSERT INTO disclosures(stamp,sector,forecast,visit,simulated) VALUES(?,?,?,?,?)",
        (stamp, sector, parent, visit, int(simulated)),
    )
    # Insert before counting so concurrent readers cannot both obtain first access.
    prior = db.execute(
        "SELECT count(*) FROM disclosures WHERE sector=? AND simulated=? AND id<?",
        (sector, int(simulated), cursor.lastrowid),
    ).fetchone()[0]
    return dict(index=cursor.lastrowid, previous=prior, stamp=stamp, sector=sector, visit=visit)


def _open(root: Path, tmp: Path, data: Document) -> Document:
    from .challenge_cli import analyze

    with archive.journal(root) as db:
        _setup(db)
        plan = _record(db, data["parent"])
        if plan["kind"] != "forecast" or plan["engine"] != environment():
            raise CaseError("Use the original forecast and matching engine.")
        training = tmp / "training.json"
        write_private(training, archive.binary(plan["inputs"]["file"]))
        frozen = plan["result"]["forecast"]
        if encode(analyze(training)["forecast"]) != encode(frozen):
            raise CaseError("Training replay differs. No later evidence opened.")
        design = next((x for x in frozen["designs"] if x["visit"] == data["visit"]), None)
        if design is None:
            raise CaseError("Choose a frozen visit.")
        token = _access(db, design["sector"], frozen["simulated"], plan["id"], design["visit"])
    # Commit the opening first. A crash or invalid measurement cannot reset exposure.
    saved = _write(tmp, "frozen.json", frozen)
    if "manifest" in data:
        supplied = fields(data, {"operation", "parent", "visit", "manifest", "files"})
        cfg, files, _ = _pixel_manifest(supplied)
        path = _study(tmp, cfg, files)
        outcome = analyze(training, [saved, path], pixels=design["visit"])
        inputs = dict(manifest=data["manifest"], files=data["files"])
    else:
        raw = _later(tmp, data, plan)
        visit = decode(raw)
        if visit["visit"] != design["visit"]:
            raise CaseError("Select the specified visit. This opening has been recorded.")
        write_private(tmp / "visit.json", raw)
        outcome = analyze(training, [saved, tmp / "visit.json"])
        inputs = dict(file=archive.pack(raw))
    with archive.journal(root) as db:
        return _public(
            _save(
                db,
                "reveal",
                plan["id"],
                plan["label"] + " · " + design["visit"],
                inputs,
                dict(**outcome, access=token),
            )
        )


def _later(tmp: Path, data: Document, plan: Document) -> bytes:
    if "sample" in data:
        from . import demo_fields

        name = data["sample"]
        if not plan["inputs"]["example"] or name not in (
            "rotated",
            "repeat",
            "gap",
            "changed",
            "contradiction",
        ):
            raise CaseError("Choose a matching simulated trial.")
        demo_fields.host(tmp / "later")
        return (tmp / "later" / f"{name}.json").read_bytes()
    return archive.binary(data["file"])


def dispatch(root: Path, data: Document) -> Document:
    action = data["operation"]
    with TemporaryDirectory() as directory:
        tmp = Path(directory)
        if action == "reveal":
            return _open(root, tmp, data)
        with archive.journal(root) as db:
            _setup(db)
            if action not in (
                "index",
                "load",
                "export",
                "note",
                "forecast",
                "aperture",
                "moments",
                "field",
                "signals",
            ):
                from . import desk_validation

                return desk_validation.execute(db, tmp, data)
            if action == "index":
                return dict(
                    records=[
                        dict(r)
                        for r in db.execute(
                            "SELECT id,kind,stamp,label,parent FROM diagnostics ORDER BY rowid DESC"
                        )
                    ],
                    opened=[
                        dict(r) for r in db.execute("SELECT * FROM disclosures ORDER BY id DESC")
                    ],
                    notes=[
                        dict(r) for r in db.execute("SELECT * FROM objections ORDER BY id DESC")
                    ],
                )
            if action in ("load", "export"):
                item = _record(db, data["id"])
                if action == "export":
                    return dict(file=archive.pack(encode(item).encode()))
                return _public(item)
            if action == "note":
                from .desk_science import record

                run = record(db, data["run"])
                if run["kind"] != "vet":
                    raise CaseError("Choose a saved diagnostic comparison.")
                i = integer(data["index"], "hypothesis", 0, len(run["result"]["explanations"]) - 1)
                hypothesis = run["result"]["explanations"][i]["name"]
                db.execute(
                    "INSERT INTO objections(stamp,run,hypothesis,body) VALUES(?,?,?,?)",
                    (archive.now(), run["id"], hypothesis, text(data["body"], "objection", 2000)),
                )
                return dict(saved=True)
            if action == "forecast":
                parent = data.get("parent", "")
                if parent:
                    prior = _record(db, parent)
                    if prior["kind"] != "forecast":
                        raise CaseError("Change a prior on a saved forecast.")
                    params, result = _forecast(
                        tmp,
                        dict(
                            file=prior["inputs"]["file"],
                            scenario=data["scenario"],
                            prior=data["prior"],
                        ),
                    )
                    params["example"] = prior["inputs"]["example"]
                else:
                    params, result = _forecast(tmp, data)
                f = result["forecast"]
                result["example"] = params["example"]
                item = _save(db, action, parent, f["target"], params, result)
                _access(db, f["training"]["sector"], f["simulated"], item["id"], "training")
                return _public(item)
            if action == "moments":
                from .challenge_pixels import moments

                item = _record(db, data["parent"])
                if item["kind"] != "field" or item["engine"] != environment():
                    raise CaseError("Choose an original field with the matching engine.")
                cfg, files, _ = _pixel_manifest(item["inputs"])
                measured = moments(_study(tmp, cfg, files), text(data["visit"], "visit", 64))
                return dict(file=archive.pack(encode(measured).encode()))
            if action == "aperture":
                if not isinstance(data["mask"], list):
                    raise CaseError("Choose a list of detector cells.")
                item = _record(db, data["parent"])
                if item["kind"] != "field":
                    raise CaseError("Choose a saved original field.")
                result = _plates(tmp, item["inputs"], data["mask"])
                return _public(
                    _save(db, action, item["id"], item["label"], dict(mask=data["mask"]), result)
                )
            if action not in ("field", "signals"):
                raise CaseError("Choose a diagnostic operation.")
            if "example" in data and (action == "signals") != (data["example"] == "detectors"):
                raise CaseError("Choose a matching simulation.")
            params = (
                _example(data["example"])
                if "example" in data
                else fields(data, {"operation", "manifest", "files"})
            )
            if action == "field":
                result = _plates(tmp, params)
                info = result["pixels"]["info"]
                sector = info["identity"]["SECTOR"]
                label = f"TIC {info['identity']['TICID']} · sector {sector}"
                item = _save(db, action, "", label, params, result)
                _access(db, sector, info["simulated"], item["id"], "pixels")
            else:
                result = _field(tmp, params)
                item = _save(db, action, "", str(len(result["clocks"])) + " clocks", params, result)
            return _public(item)
