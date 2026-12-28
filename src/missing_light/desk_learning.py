"""Rebuild local controls and accept portable predictions before exposing labels."""

from pathlib import Path
from tempfile import TemporaryDirectory

from . import demo_review
from .desk_review import attachments, bundle, download, put, read, upload
from .evidence import CaseError, Document, fields


def learning(folder: Path, example: bool, data: Document) -> Document:
    from . import training_plan, training_return, training_store

    action = data["op"]
    source = folder / "sample"
    request = folder / "request"
    store = folder / "training.sqlite"
    result = folder / "accepted"
    if action == "start":
        if example:
            demo_review.classes(source)
        else:
            source.mkdir()
            for k in ("development", "test"):
                upload(source, k + ".json", data[k])
        training_plan.prepare(source / "development.json", source / "test.json", request)
    frozen = training_plan.load(request)
    if action == "portable":
        return bundle("request.zip", request, ["request.json", "blind.json", "development.json"])
    if action == "model-file":
        return download("model.json", (result / "model.json").read_bytes())
    if action == "score":
        from .classify_cli import score_bytes
        from .desk_archive import binary

        scored = score_bytes(binary(data["file"]), (result / "model.json").read_bytes())
        return dict(audit=scored, external=True, request=frozen.summary())
    if action not in ("start", "load", "pilot", "finish", "accept"):
        raise CaseError("Select a training action.")
    if action in ("pilot", "finish", "accept") and result.exists():
        raise CaseError("This evaluation is sealed. Reopen the saved audit.")
    if action in ("finish", "accept"):
        with TemporaryDirectory() as tmp:
            returned = Path(tmp) / "return"
            if action == "finish":
                training_store.run(frozen, store)
                training_return.export(frozen, store, returned)
            else:
                returned.mkdir()
                names = {"model.json", "run.json", "return.json"}
                from .class_inputs import ARMS, TASKS

                names.update(
                    f"{task}-{arm}.json"
                    for task in TASKS
                    for arm in (ARMS if task in frozen.summary()["tasks"] else ["unavailable"])
                )
                attachments(returned, data["files"], names)
            training_return.accept(frozen, returned, source / "test.json", result)
    if result.exists():
        return dict(
            request=frozen.summary(),
            receipt=read(result / "receipt.json"),
            audit=read(result / "evaluation.json"),
        )
    state = training_store.run(frozen, store, limit=2, status=action == "load" and store.exists())
    return dict(request=frozen.summary(), progress=state)


def orbit(folder: Path, example: bool, data: Document) -> Document:
    from . import orbital_data, orbital_fit, orbital_score

    if data["op"] == "start":
        src = folder / "input"
        if example:
            demo_review.orbit(src)
        else:
            src.mkdir()
            names: set[str] = set()
            for mode in ("train", "test"):
                manifest = upload(src, mode + ".json", data[mode])
                names.update(row["file"] for row in read(manifest)["records"])
            attachments(src, data["files"], names)
        trained = orbital_data.load(src / "train.json", training=True)
        wrapper, _ = orbital_fit.fit(trained, None)
        put(folder / "model.json", wrapper)
        test = orbital_data.load(src / "test.json", training=False)
        put(folder / "audit.json", orbital_score.score(test, folder / "model.json"))
    elif data["op"] != "load":
        raise CaseError("Open the saved orbit comparison.")
    return dict(orbit=read(folder / "audit.json"))


def replay(folder: Path, example: bool, data: Document) -> Document:
    from . import replay_inputs, replay_metrics, replay_models

    action = data["op"]
    source = folder / "input"
    frozen = folder / "frozen.json"
    result = folder / "revealed.json"
    if action == "start":
        fields(
            data, {"op", "page", "example"} if example else {"op", "page", "snapshot", "catalogue"}
        )
        if example:
            demo_review.replay(source)
        else:
            source.mkdir()
            path = upload(source, "snapshot.json", data["snapshot"])
            name = read(path)["catalogue"]["file"]
            attachments(source, [dict(name=name, file=data["catalogue"])], {name})
        put(frozen, replay_models.freeze(source / "snapshot.json"))
    if action == "frozen":
        return download("frozen.json", frozen.read_bytes())
    record = replay_models.restore(frozen)
    if action in ("verify", "reveal"):
        actual = replay_models.freeze(source / "snapshot.json", version=record["version"])
        if actual["checksum"] != read(frozen)["checksum"]:
            raise CaseError("Frozen evidence differs. Restore the original inputs.")
        if action == "reveal":
            if result.exists():
                raise CaseError("Answers already opened. Reopen this study.")
            with TemporaryDirectory() as tmp:
                key = (
                    source / "outcomes.json"
                    if example
                    else upload(Path(tmp), "outcomes.json", data["file"])
                )
                answers = replay_inputs.outcomes(key, record)
                put(result, replay_metrics.reveal(record, answers))
    elif action not in ("start", "load"):
        raise CaseError("Choose a historical replay action.")
    view = read(frozen)
    if result.exists():
        view.update(read(result))
    return dict(study=view, verified=action in ("verify", "reveal"))


def run(folder: Path, meta: Document, data: Document) -> Document:
    if meta["page"] == "replay":
        return replay(folder, meta["example"], data)
    if data["op"] == "start":
        meta["orbit"] = data.get("orbit") is True
    if meta["orbit"]:
        return orbit(folder, meta["example"], data)
    return learning(folder, meta["example"], data)
