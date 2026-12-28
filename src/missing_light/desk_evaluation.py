"""Separate the cohort coordinator, anonymous predictions and later scoring."""

import sqlite3
from pathlib import Path

from . import demo_validation, partitions, trial_design, trial_methods, trial_score
from .desk_archive import binary, pack
from .desk_cases import _bind, _files, _record, _save, _write
from .evidence import CaseError, Document, decode, digest, encode, fields
from .job_plan import fingerprint
from .reference import Collection
from .storage import write_private


def _example_cohort(root: Path) -> bytes:
    source = root / "reference"
    demo_validation.cohort(source)
    spec = decode((source / "study.json").read_bytes())
    original = spec["observations"][0]
    # Two reductions share one star and one ancestry. Keep a time-split holdout too.
    spec["observations"].append(
        dict(
            original,
            id="reduction",
            parents=[original["id"]],
            sha256=digest(b"synthetic reduction"),
        )
    )
    early = spec["signals"][1]
    target = original["target"]
    spec["signals"].append(
        dict(
            early,
            id="early",
            target=target,
            claims=[
                dict(claim, host=target if claim["host"] else None) for claim in early["claims"]
            ],
        )
    )
    return encode(spec).encode()


def cohort(db: sqlite3.Connection, root: Path, data: Document) -> Document:
    raw = _example_cohort(root) if data.get("example") is True else binary(data["file"])
    if data.get("catalogue"):
        from .toi import import_toi

        base = decode(raw)
        snapshot = import_toi(
            binary(data["catalogue"]), base["captured"], base["first_blind_sector"]
        )
        if base["clock"] != snapshot["clock"]:
            raise CaseError("Keep the imported TOI clock as BJD_unspecified.")
        base["signals"].extend(snapshot["signals"])
        raw = encode(base).encode()
    book = Collection.parse(raw)
    split = partitions.partition(book)
    roles = split["assignments"]
    if not roles:
        raise CaseError("Supply observations before assigning groups.")
    verified = None
    if data.get("files"):
        files = _files(data)
        if set(files) != {key + ".json" for key in roles}:
            raise CaseError("Select the complete set of observation ID.json files.")
        # Collection.parse restricts record IDs to a plain component.
        for name, content in files.items():
            if ":" in name:
                raise CaseError("Use portable observation IDs for the table audit.")
            write_private(root / name, binary(content))
        verified = partitions.verify_tables(book, root)
    proposed = roles
    if data.get("proposal"):
        saved = decode(binary(data["proposal"]))
        if not isinstance(saved, dict) or saved.get("snapshot") != book.fingerprint:
            raise CaseError("The proposed split belongs to another snapshot.")
        proposed = saved["assignments"]
    elif data.get("collision") and data.get("example") is True:
        proposed = dict(roles, reduction="blind")
    blocked = None
    try:
        partitions.audit(book, proposed)
    except CaseError as exc:
        if not isinstance(proposed, dict) or set(proposed) != set(roles):
            raise
        for group in split["groups"]:
            keys = group["members"]
            wrong = next((k for k in keys if proposed[k] != roles[k]), None)
            if wrong is not None:
                partner = next((k for k in keys if proposed[k] != proposed[wrong]), None)
                blocked = dict(member=wrong, partner=partner, reason=str(exc))
                break
        if blocked is None:
            raise
    # Return only safe dependency evidence. An association from a future claim
    # can link two records without disclosing the host, signal ID or disposition.
    groups = []
    policies = []
    for group in split["groups"]:
        records = [book.records[k] for k in group["members"]]
        reasons = sorted({link["via"].split("/")[0] for link in group["links"]})
        groups.append(
            dict(
                role=group["role"],
                reason=group["reason"],
                links=reasons,
                rows=[
                    dict(id=r.id, sector=r.sector, parents=r.parents, target=r.target)
                    for r in records
                ],
            )
        )
        if group["role"] in ("blind", "quarantine"):
            continue
        names = {r.target for r in records}
        for signal in book.signals.values():
            if signal.target in names and signal.available <= book.as_of:
                v = signal.verdicts(book.as_of)
                policies.append(
                    dict(
                        signal=signal.id,
                        target=signal.target,
                        agreement=v["agreement"],
                        latest=v["latest"],
                        claims=[
                            dict(date=c.available, source=c.source, label=c.disposition)
                            for c in signal.claims
                            if c.available <= book.as_of
                        ],
                    )
                )
    report = dict(
        snapshot=book.fingerprint,
        as_of=book.as_of,
        first_blind_sector=book.first_blind_sector,
        groups=groups,
        verified=verified,
        counts=split["counts"],
        empty=split["empty_roles"],
        policies=policies,
        blocked=blocked,
        assignments=None if blocked else roles,
        example=data.get("example") is True,
    )
    kind = "collision" if blocked else "cohort"
    return _save(db, kind, "", f"{len(roles)} observations · {book.as_of}", {}, report)


def _demo(root: Path) -> Path:
    folder = root / "input"
    demo_validation.trial(folder)
    study = root / "simulated"
    trial_design.build(folder / "trial.json", study)
    return study


def _curves(root: Path, data: Document) -> Document:
    folder = root / "curves"
    folder.mkdir(mode=0o700)
    write_private(folder / "manifest.json", binary(data["manifest"]))
    manifest = trial_design.manifest_at(folder)
    files = _files(data)
    if set(files) != {key + ".json" for key in manifest["curves"]}:
        raise CaseError("Select exactly the anonymous curve files. Keep the key separate.")
    for key in manifest["curves"]:
        name = key + ".json"
        write_private(folder / name, binary(files[name]))
        trial_design.curve_at(folder, manifest, key)
    return manifest


def _sealed(db: sqlite3.Connection, root: Path, data: Document) -> Document:
    simulated = data.get("example") is True
    if simulated:
        public = _demo(root) / "curves"
        inputs = dict(
            manifest=pack((public / "manifest.json").read_bytes()),
            files=[
                dict(name=p.name, file=pack(p.read_bytes()))
                for p in sorted(public.glob("*.json"))
                if p.name != "manifest.json"
            ],
        )
    else:
        inputs = dict(manifest=data["manifest"], files=data["files"])
    manifest = _curves(root, inputs)
    study = fingerprint(manifest)
    returns = {}
    gaps = []
    for arm, method in zip(("a", "b"), ("box", "cap-bright"), strict=True):
        dst = root / (arm + ".json")
        if data.get(arm):
            raw = binary(data[arm])
            write_private(dst, raw)
        else:
            trial_methods.run_method(root / "curves", method, dst)
            raw = dst.read_bytes()
        doc = decode(raw)
        if doc["study"] != study:
            raise CaseError("Submission and inventory differ.")
        ids = set(manifest["curves"])
        predictions = doc["predictions"]
        if not isinstance(predictions, dict) or set(predictions) - ids:
            raise CaseError("Unexpected prediction outside the selected inventory.")
        missing = sorted(ids - set(predictions))
        if missing:
            gaps.append(dict(arm=arm, missing=missing))
            continue
        trial_score._submission(dst, manifest)
        returns[arm] = dict(
            method=doc["method"],
            sha256=digest(raw),
            abstained=sum(p["decision"] == "abstain" for p in predictions.values()),
        )
        inputs[arm] = pack(raw)
    if not gaps and returns["a"]["method"] == returns["b"]["method"]:
        raise CaseError("Choose two distinct methods.")
    kind = "incomplete" if gaps else "sealed"
    report = dict(
        study=study,
        prior_scores=db.execute(
            "SELECT count(*) FROM diagnostics WHERE kind='comparison' AND label=?", (study,)
        ).fetchone()[0],
        search=manifest["search"],
        curves=len(manifest["curves"]),
        submissions=returns,
        gaps=gaps,
        example=simulated,
        development=data.get("development", False),
    )
    return _save(db, kind, "", study[:10], {} if gaps else inputs, report)


def _traces(root: Path, manifest: Document, key: Document) -> list[Document]:
    traces = []
    for target in key["targets"]:
        pair = {}
        for name in ("original", "injected"):
            token = target["arms"][name]
            if token not in manifest["curves"]:
                raise CaseError("Unknown curve in answer key.")
            pair[name] = trial_design.curve_at(root / "curves", manifest, token)
        if pair["original"]["time"] != pair["injected"]["time"]:
            raise CaseError("Control and injection clocks differ.")
        traces.append(
            dict(
                time=pair["original"]["time"],
                original=pair["original"]["flux"],
                injected=pair["injected"]["flux"],
            )
        )
    return traces


def trials(db: sqlite3.Connection, root: Path, data: Document) -> Document:
    if data["operation"] == "seal":
        fields(
            data,
            {"operation", "example"}
            if data.get("example") is True
            else {"operation", "manifest", "files", "a", "b"},
        )
        return _sealed(db, root, data)
    if data["operation"] == "inject":
        spec = decode(binary(data["manifest"]))
        files = _files(data)
        for i, source in enumerate(spec["sources"]):
            source["table"] = _bind(root, files, source["table"], i)
        study = root / "open"
        trial_design.build(_write(root, "design.json", spec), study)
        public = study / "curves"
        prepared = dict(
            manifest=pack((public / "manifest.json").read_bytes()),
            development=True,
            files=[
                dict(name=p.name, file=pack(p.read_bytes()))
                for p in sorted(public.glob("*.json"))
                if p.name != "manifest.json"
            ],
        )
        frozen = _sealed(db, root, prepared)
        later = root / "score"
        later.mkdir(mode=0o700)
        return trials(
            db,
            later,
            dict(
                operation="compare",
                parent=frozen["id"],
                file=pack((study / "truth.json").read_bytes()),
            ),
        )
    parent = _record(db, data["parent"])
    if parent["kind"] != "sealed":
        raise CaseError("Freeze two complete submissions before supplying answers.")
    old = parent["result"]
    params = parent["inputs"]
    manifest = _curves(root, params)
    if fingerprint(manifest) != old["study"]:
        raise CaseError("Restore the original trial inventory.")
    paths = []
    for arm in ("a", "b"):
        path = root / (arm + ".json")
        raw = binary(params[arm])
        if digest(raw) != old["submissions"][arm]["sha256"]:
            raise CaseError("Prediction changed after freezing.")
        write_private(path, raw)
        trial_score._submission(path, manifest)
        paths.append(path)
    key = (_demo(root) / "truth.json").read_bytes() if old["example"] else binary(data["file"])
    write_private(root / "truth.json", key)
    comparison = trial_score.compare(root, *paths)
    comparison["traces"] = _traces(root, manifest, decode(key))
    comparison["example"] = old["example"]
    comparison["development"] = old.get("development", False)
    comparison["opened"] = db.execute(
        "SELECT count(*) FROM diagnostics WHERE kind='comparison' AND label=?", (old["study"],)
    ).fetchone()[0]
    return _save(
        db, "comparison", parent["id"], old["study"], dict(key_sha256=digest(key)), comparison
    )
