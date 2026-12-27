"""Freeze the scientific split and give a trusted worker only blind test measurements."""

import platform
import re
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path

import numpy as np

from .class_inputs import ARMS, TASKS, identities, measurements, records
from .class_models import ROUNDS, task_samples
from .classify_cli import development
from .evidence import CaseError, Document, decode, digest, encode, fields, read_input, text
from .job_plan import fingerprint, write_new
from .storage import check_directory

FORMAT = "training/1"
type Step = tuple[str, str, int]


def runtime() -> Document:
    return dict(
        python=platform.python_version(),
        system=platform.system(),
        architecture=platform.machine(),
        numpy=np.__version__,
        package=version("missing-light"),
    )


def engine() -> str:
    modules = (
        "class_inputs",
        "class_models",
        "class_metrics",
        "classify_cli",
        "training_plan",
        "training_store",
        "training_return",
        "evidence",
        "reference",
        "pixel_inputs",
    )
    return fingerprint(
        [
            FORMAT,
            version("missing-light"),
            np.__version__,
            *((Path(__file__).with_name(f"{m}.py")).read_text(encoding="utf-8") for m in modules),
        ]
    )


@contextmanager
def stage(out: Path) -> Iterator[Path]:
    """Publish a complete directory. Never merge files with an earlier result."""
    if out.exists() or out.is_symlink():
        raise CaseError("Choose a new output directory.")
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".training-") as root:
        staged = Path(root) / "pending"
        staged.mkdir(mode=0o700)
        yield staged
        if out.exists() or out.is_symlink():
            raise CaseError("Output appeared during the run. Choose a new directory.")
        staged.rename(out)


@dataclass(frozen=True)
class Request:
    raw: bytes
    blind: list[Document]
    specification: Document
    steps: list[Step]
    key: str

    def summary(self) -> Document:
        return dict(
            request=self.key,
            split=self.specification["split"],
            total=len(self.steps),
            tasks=self.specification["tasks"],
        )


def plan(raw: bytes, values: object, test: str) -> Request:
    data, excluded = development(raw)
    if not re.fullmatch("[0-9a-f]{64}", test):
        raise CaseError("Expected the original test fingerprint.")
    if not isinstance(values, list) or not 1 <= len(values) <= 12000:
        raise CaseError("Expected blind test measurements in their original order.")
    blind = [dict(features=None if item is None else measurements(item)) for item in values]
    if any(
        digest(("measurements/" + encode(row["features"])).encode()) in excluded
        for row in blind
        if row["features"] is not None
    ):
        raise CaseError("Test measurements overlap development.")
    tasks = []
    for task in TASKS:
        spec, *_ = task_samples(task, data["train"], data["calibrate"])
        if "reason" not in spec:
            tasks.append(task)
    if not tasks:
        raise CaseError("Insufficient independent labels for portable training.")
    if len(encode(sorted(excluded))) > 7_500_000:
        raise CaseError("Reduce linked identities before exporting the model.")
    steps = [
        (task, arm, i)
        for task in tasks
        for arm in ARMS
        if arm != "rules"
        for i in range(1, ROUNDS + 1)
    ]
    spec = dict(
        version=FORMAT,
        engine=engine(),
        development=digest(raw),
        test=test,
        blind=fingerprint(blind),
        seed=data["seed"],
        tasks=tasks,
        methods=ARMS,
        rounds=ROUNDS,
        split=dict(train=len(data["train"]), calibrate=len(data["calibrate"]), test=len(blind)),
    )
    return Request(raw, blind, spec, steps, fingerprint(spec))


def prepare(development_path: Path, test_path: Path, out: Path) -> Document:
    raw = read_input(development_path)
    test = read_input(test_path)
    _, excluded = development(raw)
    sample = fields(decode(test), {"source", "records"})
    text(sample["source"], "sample source")
    rows = records(sample["records"])
    if identities(rows) & excluded:
        raise CaseError("Test signals, systems or measurements overlap development.")
    values = [r["features"] for r in rows]
    request = plan(raw, values, digest(test))
    with stage(out) as folder:
        write_new(folder / "development.json", raw)
        write_new(folder / "blind.json", encode(values).encode())
        write_new(
            folder / "request.json",
            encode(dict(request=request.key, specification=request.specification)).encode(),
        )
    return request.summary()


def load(folder: Path) -> Request:
    check_directory(folder)
    content = fields(decode(read_input(folder / "request.json")), {"request", "specification"})
    spec = content["specification"]
    if not isinstance(spec, dict) or not isinstance(spec.get("test"), str):
        raise CaseError("Invalid training request.")
    request = plan(
        read_input(folder / "development.json"),
        decode(read_input(folder / "blind.json")),
        spec["test"],
    )
    if request.key != content["request"] or encode(spec) != encode(request.specification):
        raise CaseError("Request, split or training software changed. Check the original copy.")
    return request
