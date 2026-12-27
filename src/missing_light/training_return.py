"""Return a data-only model and verify every blind prediction before joining test labels."""

from collections.abc import Callable, Iterator
from pathlib import Path

from .class_inputs import ARMS, TASKS
from .class_metrics import predict_rows
from .classify_cli import fit_bytes, score_bytes
from .evidence import (
    CaseError,
    Document,
    decode,
    digest,
    encode,
    fields,
    integer,
    number,
    read_input,
    read_regular,
    text,
)
from .inspection import render_view
from .job_plan import fingerprint, write_new
from .storage import check_directory, write_private
from .training_plan import FORMAT, Request, runtime, stage
from .training_store import restore

ATOL = 1e-10


def forecasts(request: Request, wrapper: Document) -> Iterator[tuple[str, list[Document]]]:
    model = wrapper["model"]
    for name in TASKS:
        spec = model["tasks"][name]
        for arm in ARMS if spec["arms"] else ("unavailable",):
            rows = predict_rows(spec, arm, request.blind, model["threshold"])
            yield f"{name}-{arm}.json", rows


def export(request: Request, path: Path, out: Path) -> Document:
    wrapper, log = restore(request, path)
    files: dict[str, str] = {}
    with stage(out) as folder:

        def save(name: str, obj: object) -> None:
            raw = (encode(obj) + "\n").encode()
            write_new(folder / name, raw)
            files[name] = digest(raw)

        save("model.json", wrapper)
        save("run.json", log)
        for name, rows in forecasts(request, wrapper):
            save(name, rows)
        body = dict(request=request.key, version=FORMAT, files=files.copy())
        save("return.json", dict(manifest=body, checksum=fingerprint(body)))
    return dict(**request.summary(), model=wrapper["checksum"], files=len(files))


def _check_fit(request: Request, wrapper: Document, log: Document) -> None:
    """Replay the returned trees, including preprocessing, ordering and calibration."""
    fields(wrapper, {"model", "checksum"})
    model = wrapper["model"]
    if fingerprint(model) != wrapper["checksum"]:
        raise CaseError("Model checksum mismatch.")
    fields(log, {"runtime", "steps", "tip"})
    env = fields(log["runtime"], set(runtime()))
    for name, value in env.items():
        text(value, name)
    if any(env[k] != runtime()[k] for k in ("numpy", "package")):
        raise CaseError("Incompatible worker software.")
    steps = log["steps"]
    if not isinstance(steps, list) or len(steps) != len(request.steps):
        raise CaseError("Incomplete run record.")
    chain = request.key
    position = 0

    def replay(task: str, arm: str, i: int, _grow: Callable[[], Document]) -> Document:
        nonlocal chain, position
        row = fields(steps[position], {"step", "seconds", "peak_rss_bytes"})
        if row["peak_rss_bytes"] is not None:
            integer(row["peak_rss_bytes"], "worker process peak")
        if row["step"] != [task, arm, i] or number(row["seconds"], "tree duration") < 0:
            raise CaseError("Unexpected training history.")
        tree: Document = model["tasks"][task]["arms"][arm]["trees"][i - 1]
        chain = fingerprint([chain, dict(**row, tree=tree)])
        position += 1
        return tree

    rebuilt = fit_bytes(request.raw, replay)["model"]
    if chain != log["tip"] or position != len(steps):
        raise CaseError("Tree history does not match this run.")
    for task in TASKS:
        for arm, fit in rebuilt["tasks"][task]["arms"].items():
            original = model["tasks"][task]["arms"][arm]["temperature"]
            if abs(fit["temperature"] - number(original, "temperature")) > ATOL:
                raise CaseError("Local calibration disagrees with the returned model.")
            fit["temperature"] = original
    if fingerprint(rebuilt) != wrapper["checksum"]:
        raise CaseError("Fitted configuration differs from the frozen request.")


def _compare(actual: object, expected: list[Document]) -> float:
    if not isinstance(actual, list) or len(actual) != len(expected):
        raise CaseError("Incomplete predictions.")
    delta = 0.0
    for row, reference in zip(actual, expected, strict=True):
        fields(row, set(reference))
        if row["decision"] != reference["decision"]:
            raise CaseError("Local and worker decisions disagree.")
        if "p" in reference:
            for key in ("raw", "calibrated", "p"):
                scores = row[key]
                if not isinstance(scores, list) or len(scores) != len(reference[key]):
                    raise CaseError("Incomplete probability vector.")
                for score, target in zip(scores, reference[key], strict=True):
                    value = number(score, "probability")
                    delta = max(delta, abs(value - target))
                    if not 0 <= value <= 1 or delta > ATOL:
                        raise CaseError("Local and worker probabilities disagree.")
    return delta


def accept(request: Request, bundle: Path, test: Path, out: Path) -> Document:
    check_directory(bundle)
    envelope = fields(decode(read_input(bundle / "return.json")), {"manifest", "checksum"})
    manifest = fields(envelope["manifest"], {"version", "request", "files"})
    if (
        envelope["checksum"] != fingerprint(manifest)
        or manifest["version"] != FORMAT
        or manifest["request"] != request.key
        or not isinstance(manifest["files"], dict)
    ):
        raise CaseError("Invalid return or different training request.")
    pending = manifest["files"].copy()

    def checked(name: str) -> bytes:
        if name not in pending:
            raise CaseError("Missing return file in manifest.")
        raw = read_input(bundle / name)
        if digest(raw) != pending.pop(name):
            raise CaseError("Damaged return file.")
        return raw

    model_raw = checked("model.json")
    wrapper = decode(model_raw)
    log = decode(checked("run.json"))
    _check_fit(request, wrapper, log)
    delta = 0.0
    comparisons = 0
    for name, reference in forecasts(request, wrapper):
        delta = max(delta, _compare(decode(checked(name)), reference))
        comparisons += len(reference)
    if pending:
        raise CaseError("Unexpected file in return manifest.")
    raw = read_input(test)
    if digest(raw) != request.specification["test"]:
        raise CaseError("Use the exact original test file, including its original order.")
    result = score_bytes(raw, model_raw)
    if (
        fingerprint([dict(features=r["features"]) for r in result["records"]])
        != request.specification["blind"]
    ):
        raise CaseError("Test features disagree with the frozen request.")
    outputs = {
        "model.json": model_raw,
        "evaluation.json": (encode(result) + "\n").encode(),
        "audit.html": render_view(result, "classify").encode(),
        "run.json": (encode(log) + "\n").encode(),
    }
    summary = dict(
        **request.summary(),
        model=wrapper["checksum"],
        compared=comparisons,
        max_absolute_difference=delta,
        tolerance=ATOL,
    )
    receipt = dict(
        **summary,
        version=FORMAT,
        returned=envelope["checksum"],
        local=runtime(),
        specification=request.specification,
        files={name: digest(data) for name, data in outputs.items()},
    )
    outputs["receipt.json"] = (encode(receipt) + "\n").encode()
    if out.exists():
        check_directory(out)
        for name, data in outputs.items():
            path = out / name
            if (
                path.is_symlink()
                or not path.is_file()
                or path.stat().st_size != len(data)
                or read_regular(path, len(data)) != data
            ):
                raise CaseError("Conflicting local output. Choose a new directory.")
        return dict(**summary, added=0)
    with stage(out) as folder:
        for name, data in outputs.items():
            write_private(folder / name, data)
    return dict(**summary, added=1)
