"""Rehearse an interrupted worker and check data-only returns against the direct classifier."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from missing_light import training_plan
from missing_light.classify_cli import fit, score
from missing_light.cli import main
from missing_light.evidence import CaseError, Document, digest, encode
from missing_light.job_plan import fingerprint
from missing_light.training_plan import Request, load, prepare, stage
from missing_light.training_return import accept, export
from missing_light.training_store import Journal, open_store, run


def read(path: Path) -> Document:
    obj: Document = json.loads(path.read_bytes())
    return obj


def write(path: Path, obj: object) -> Path:
    path.write_bytes(encode(obj).encode())
    return path


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("work") / "simulated study"
    script = Path(__file__).parents[1] / "examples/signal_classes.py"
    subprocess.run([sys.executable, "-I", str(script), str(folder)], check=True)
    prepare(folder / "development.json", folder / "test.json", folder / "request")
    return folder


@pytest.fixture(scope="module")
def job(demo: Path) -> Request:
    return load(demo / "request")


@pytest.fixture(scope="module")
def bundle(job: Request, demo: Path) -> Path:
    db = demo / "worker.sqlite"
    assert run(job, db, limit=52)["next"] == ("cause", "balanced", 5)
    resumed = run(job, db)
    assert (resumed["completed"], resumed["reused"], resumed["added"]) == (216, 52, 164)
    export(job, db, demo / "return")
    return demo / "return"


def test_blind_rows_and_exact_split(demo: Path, job: Request) -> None:
    test = read(demo / "test.json")
    assert [r["features"] for r in job.blind] == [r["features"] for r in test["records"]]
    assert job.specification["split"] == dict(train=360, calibrate=180, test=412)
    assert (demo / "request" / "development.json").read_bytes() == (
        demo / "development.json"
    ).read_bytes()
    assert {p.name for p in (demo / "request").iterdir()} == {
        "blind.json",
        "development.json",
        "request.json",
    }
    blob = (demo / "request" / "blind.json").read_text()
    for k in ("labels", "target", "group", "test-0000", "source", "segment"):
        assert k not in blob


@pytest.mark.parametrize("key", ["target", "features", "group", "id", "links"])
def test_refuse_overlap_before_training(demo: Path, tmp_path: Path, key: str) -> None:
    dev = read(demo / "development.json")
    test = read(demo / "test.json")
    row = dev["calibrate"][0]
    test["records"][0][key] = [row["target"]] if key == "links" else row[key]
    with pytest.raises(CaseError, match="overlap"):
        prepare(demo / "development.json", write(tmp_path / "test", test), tmp_path / "request")
    assert not (tmp_path / "request").exists()


@pytest.mark.parametrize("file", ["development", "blind", "request"])
def test_reject_mutation(demo: Path, tmp_path: Path, file: str) -> None:
    folder = shutil.copytree(demo / "request", tmp_path / "copy")
    path = folder / f"{file}.json"
    data = json.loads(path.read_bytes())
    if file == "blind":
        data.reverse()
    elif file == "development":
        data["threshold"] = 0.7
    else:
        data["specification"]["rounds"] = 100
    write(path, data)
    with pytest.raises(CaseError, match="changed"):
        load(folder)


def test_identity_changes_with_engine(demo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(training_plan, "engine", lambda: "new implementation")
    with pytest.raises(CaseError, match="changed"):
        load(demo / "request")


def test_pause_status_and_early_export(job: Request, tmp_path: Path) -> None:
    db = tmp_path / "worker.sqlite"
    with pytest.raises(CaseError, match="No training"):
        run(job, db, status=True)
    assert not db.exists()
    assert run(job, db, seconds=1e-12)["stopped"] == "time budget"
    assert run(job, db, reserve_mib=2**50)["stopped"] == "disk reserve"
    pilot = run(job, db, limit=3)
    assert pilot["completed"] == 3 and pilot["stopped"] == "step budget"
    assert pilot["remaining_payload_bytes"] > 0 and pilot["resources"]["free_bytes"] > 0
    assert pilot["remaining_tree_seconds"][1] >= pilot["remaining_tree_seconds"][0] >= 0
    current = run(job, db, status=True)
    assert current["next"] == ("cause", "natural", 4) and current["added"] == 0
    assert current["tip"] == pilot["tip"]
    with pytest.raises(CaseError, match="incomplete"):
        export(job, db, tmp_path / "return")
    assert not (tmp_path / "return").exists()


def test_request_and_runtime_isolation(job: Request, tmp_path: Path, demo: Path) -> None:
    db = tmp_path / "worker.sqlite"
    run(job, db, limit=2)
    data = read(demo / "development.json")
    data["seed"] += 1
    prepare(write(tmp_path / "dev", data), demo / "test.json", tmp_path / "other")
    with pytest.raises(CaseError, match="Different"):
        run(load(tmp_path / "other"), db)
    with closing(sqlite3.connect(db, autocommit=True)) as connection:
        connection.execute("UPDATE run SET environment='{}'")
    with pytest.raises(CaseError, match="Different"):
        run(job, db)


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM steps WHERE position=1",
        "DELETE FROM steps WHERE position=2",
        "UPDATE run SET tip='other'",
        "UPDATE steps SET payload='{}' WHERE position=0",
    ],
)
def test_torn_checkpoint_fails_closed(job: Request, tmp_path: Path, sql: str) -> None:
    db = tmp_path / "broken.sqlite"
    run(job, db, limit=3)
    with closing(sqlite3.connect(db, autocommit=True)) as connection:
        connection.execute(sql)
    with pytest.raises(CaseError):
        run(job, db)


def test_competing_writer_cannot_append_twice(job: Request, tmp_path: Path) -> None:
    db = tmp_path / "worker.sqlite"
    with open_store(db, job, create=True) as connection:
        stale = Journal(connection, job, db, 1, None, 0)
        run(job, db, limit=1)
        with pytest.raises(CaseError, match="Another worker"):
            stale(*job.steps[0], lambda: {})
    assert run(job, db, status=True)["completed"] == 1


def test_unrelated_database_preserved(job: Request, tmp_path: Path) -> None:
    db = tmp_path / "other.sqlite"
    with closing(sqlite3.connect(db, autocommit=True)) as connection:
        connection.execute("CREATE TABLE unrelated(value INTEGER)")
    before = db.read_bytes()
    with pytest.raises(CaseError, match="local training store"):
        run(job, db)
    assert db.read_bytes() == before


def test_return_unchanged_and_equivalent_to_uninterrupted(
    demo: Path, job: Request, bundle: Path, tmp_path: Path
) -> None:
    db = demo / "worker.sqlite"
    repeated = run(job, db)
    assert repeated["added"] == 0 and repeated["remaining"] == 0
    other = tmp_path / "return"
    export(job, db, other)
    assert {p.name: p.read_bytes() for p in other.iterdir()} == {
        p.name: p.read_bytes() for p in bundle.iterdir()
    }
    home = tmp_path / "home"
    receipt = accept(job, other, demo / "test.json", home)
    if os.name == "posix":
        assert db.stat().st_mode & 0o077 == 0
        for folder in (demo / "request", other, home):
            assert folder.stat().st_mode & 0o077 == 0
            assert all(f.stat().st_mode & 0o077 == 0 for f in folder.iterdir())
    assert receipt["compared"] == 412 * 12 and receipt["max_absolute_difference"] == 0
    assert read(home / "model.json") == fit(demo / "development.json")
    assert read(home / "evaluation.json") == score(demo / "test.json", home / "model.json")
    assert "classification/1" in (home / "audit.html").read_text(encoding="utf-8")
    assert accept(job, other, demo / "test.json", home)["added"] == 0
    (home / "model.json").write_bytes(b"other")
    with pytest.raises(CaseError, match="Conflicting"):
        accept(job, other, demo / "test.json", home)
    assert (home / "model.json").read_bytes() == b"other"


def replace_file(folder: Path, name: str, data: object) -> None:
    raw = write(folder / name, data).read_bytes()
    envelope = read(folder / "return.json")
    envelope["manifest"]["files"][name] = digest(raw)
    envelope["checksum"] = fingerprint(envelope["manifest"])
    write(folder / "return.json", envelope)


@pytest.mark.parametrize(
    "change",
    [
        "raw",
        "calibrated",
        "p",
        "decision",
        "reverse",
        "missing",
        "settings",
        "calibration",
        "history",
        "cut",
        "digest",
    ],
)
def test_check_beyond_manifest(
    demo: Path, job: Request, bundle: Path, tmp_path: Path, change: str
) -> None:
    folder = shutil.copytree(bundle, tmp_path / "return")
    file = "cause-natural.json"
    rows = json.loads((folder / file).read_bytes())
    if change in ("settings", "calibration"):
        wrapper = read(folder / "model.json")
        if change == "settings":
            wrapper["model"]["threshold"] += 0.01
        else:
            wrapper["model"]["tasks"]["cause"]["arms"]["natural"]["temperature"] += 0.1
        wrapper["checksum"] = fingerprint(wrapper["model"])
        replace_file(folder, "model.json", wrapper)
    elif change == "history":
        log = read(folder / "run.json")
        log["steps"][0]["seconds"] += 1
        replace_file(folder, "run.json", log)
    elif change == "digest":
        (folder / file).write_bytes(b"[]")
    elif change == "missing":
        (folder / file).unlink()
    else:
        if change == "reverse":
            rows.reverse()
        elif change == "cut":
            rows.pop()
        elif change == "decision":
            rows[0]["decision"] = "missed"
        else:
            rows[0][change][0] += 0.001
        replace_file(folder, file, rows)
    with pytest.raises((CaseError, FileNotFoundError)):
        accept(job, folder, demo / "test.json", tmp_path / "home")
    assert not (tmp_path / "home").exists()


def test_test_labels_are_bound_but_never_transferred(
    demo: Path, job: Request, bundle: Path, tmp_path: Path
) -> None:
    sample = read(demo / "test.json")
    sample["records"][0]["labels"] = {}
    new = write(tmp_path / "changed", sample)
    prepare(demo / "development.json", new, tmp_path / "other")
    other = load(tmp_path / "other")
    assert job.blind == other.blind and job.key != other.key
    with pytest.raises(CaseError, match="different training request"):
        accept(other, bundle, new, tmp_path / "home")
    with pytest.raises(CaseError, match="original test"):
        accept(job, bundle, new, tmp_path / "home")


def test_cli_resume_and_json(
    demo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = ["training", "run", str(demo / "request"), "--store", str(tmp_path / "state")]
    assert main([*args, "--steps", "2"]) == 1
    summary = capsys.readouterr().out
    assert "2/216 committed" in summary and "training run" in summary
    assert main([*args, "--steps", "0", "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "failed"
    args[1] = "status"
    assert main([*args, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["completed"] == 2


def test_interrupted_publication(tmp_path: Path) -> None:
    out = tmp_path / "result"
    with pytest.raises(KeyboardInterrupt), stage(out) as folder:
        (folder / "one.json").write_bytes(b"{}")
        raise KeyboardInterrupt
    assert not out.exists()


def test_visible_memory_ceiling_and_unlimited_worker(tmp_path: Path) -> None:
    from missing_light.training_store import memory_group

    membership = tmp_path / "scope"
    group = tmp_path / "group"
    group.mkdir()
    membership.write_text("0::/group")
    assert memory_group(membership, tmp_path) == (None, None)
    (group / "memory.max").write_text("max")
    (group / "memory.current").write_text("90")
    assert memory_group(membership, tmp_path) == (None, None)
    (group / "memory.max").write_text("1000")
    assert memory_group(membership, tmp_path) == (1000, 90)
    (tmp_path / "memory.max").write_text("900")
    (tmp_path / "memory.current").write_text("175")
    assert memory_group(membership, tmp_path) == (900, 175)
    membership.write_text("0::/../../")
    assert memory_group(membership, tmp_path) == (None, None)


def test_process_exit_during_tree_commit_and_restored_resume(
    job: Request, tmp_path: Path, demo: Path
) -> None:
    from missing_light import snapshots

    code = """
import os,sys
from contextlib import contextmanager
from pathlib import Path
from missing_light import training_store as ts
from missing_light.training_plan import load
transaction = ts.transaction
@contextmanager
def interrupted(db):
    with transaction(db):
        yield
        if db.execute("SELECT count(*) FROM steps").fetchone()==(3,):
            os._exit(71)
ts.transaction=interrupted
ts.run(load(Path(sys.argv[1])),Path('worker.db'),limit=5)
"""
    process = subprocess.run(
        [sys.executable, "-I", "-c", code, str(demo / "request")], cwd=tmp_path, timeout=60
    )
    assert process.returncode == 71
    db = tmp_path / "worker.db"
    assert run(job, db, status=True)["completed"] == 2
    backup = tmp_path / "backup"
    receipt = snapshots.create(db, backup)
    assert receipt["records"] == 2
    resume = tmp_path / "resumed"
    snapshots.restore(backup, resume, receipt["sha256"])
    result = run(job, resume, limit=2)
    assert (result["reused"], result["added"], result["completed"]) == (2, 2, 4)
    assert run(job, db, status=True)["completed"] == 2
    with closing(sqlite3.connect(db, autocommit=True)) as con:
        con.execute("DELETE FROM steps WHERE position=0")
    with pytest.raises(CaseError, match="training step"):
        snapshots.create(db, tmp_path / "bad")
    assert not (tmp_path / "bad").exists()
