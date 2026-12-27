"""Database copy boundaries, recovery under interrupted writes and scientific replay."""

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from missing_light import snapshots, storage
from missing_light.cli import main
from missing_light.evidence import CaseError
from missing_light.investigation import Case
from missing_light.measurement import Window

RAW = (Path(__file__).parents[1] / "examples/window.json").read_bytes()


@pytest.fixture
def case(tmp_path: Path) -> Case:
    study = Case(tmp_path / "source #1.sqlite")
    study.create("Is this measured?", "Observer")
    study.revise("original", "Observer", raw=RAW)
    study.plan(2, Window("1", "1.2", 17, minimum=3), "Observer")
    study.execute(3, "Observer")
    return study


def test_live_backup_and_replay(case: Case, tmp_path: Path) -> None:
    output = tmp_path / "backup.sqlite"
    restored = tmp_path / "new.sqlite"
    expected = case.check()
    with closing(sqlite3.connect(case.path, autocommit=True)) as writer:
        assert writer.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        # Committed data still resident in WAL must travel. A later uncommitted edit must not.
        case.replay(3, "B")
        committed = case.check()
        assert committed["entries"] == expected["entries"] + 1
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("DELETE FROM inputs")
        receipt = snapshots.create(case.path, output)
        writer.execute("ROLLBACK")
    assert receipt["records"] == committed["entries"]
    checksum = hashlib.sha256(output.read_bytes()).hexdigest()
    assert receipt["sha256"] == checksum
    assert snapshots.verify(output, checksum) == receipt
    assert snapshots.restore(output, restored, checksum) == receipt
    assert restored.read_bytes() == output.read_bytes()
    assert not restored.samefile(output)
    copy = Case(restored)
    assert copy.check() == committed
    replay = copy.replay(3, "C").data
    assert replay["comparison"]["passed"]
    assert replay["output"]["loss_ppm"] == pytest.approx(2500)
    assert case.check() == committed
    assert snapshots.verify(output, checksum) == receipt
    if os.name == "posix":
        assert all(p.stat().st_mode & 0o077 == 0 for p in [output, restored])


def test_cli_receipt_and_changed_content(
    case: Case, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "archive"
    dest = tmp_path / "copy"
    commands = ["snapshot", "create", str(case.path), "--out", str(output), "--json"]
    assert main(commands) == 0
    original = json.loads(capsys.readouterr().out)
    assert original["store"] == "investigation"
    assert main(commands) == 2
    assert "unchanged" in json.loads(capsys.readouterr().out)["error"]
    expected = ["--expect", original["sha256"], "--json"]
    assert main(["snapshot", "verify", str(output), *expected]) == 0
    assert json.loads(capsys.readouterr().out) == original
    output.write_bytes(output.read_bytes()[:-7])
    assert main(["snapshot", "restore", str(output), "--out", str(dest), *expected]) == 2
    assert "differs" in json.loads(capsys.readouterr().out)["error"]
    assert not dest.exists()
    assert not list(tmp_path.glob(".ml-stage-*"))


@pytest.mark.parametrize("suffix", ["-wal", "-shm", "-journal"])
def test_sidecar_or_collision_never_merged(case: Case, tmp_path: Path, suffix: str) -> None:
    saved = tmp_path / "closed"
    copy = tmp_path / "copy"
    receipt = snapshots.create(case.path, saved)
    checksum = receipt["sha256"]
    before = case.path.read_bytes()
    with pytest.raises(FileExistsError):
        snapshots.restore(saved, case.path, checksum)
    assert case.path.read_bytes() == before
    side = tmp_path / ("copy" + suffix)
    side.write_bytes(b"other")
    with pytest.raises(CaseError, match="companion"):
        snapshots.restore(saved, copy, checksum)
    with pytest.raises(CaseError, match="companion"):
        snapshots.create(case.path, copy)
    assert not copy.exists() and side.read_bytes() == b"other"
    (tmp_path / ("closed" + suffix)).write_bytes(b"other")
    with pytest.raises(CaseError, match="companion"):
        snapshots.verify(saved, checksum)


@pytest.mark.parametrize(
    "sql",
    [
        "PRAGMA user_version=99",
        "ALTER TABLE state ADD COLUMN unknown TEXT",
        "DELETE FROM inputs",
        "DELETE FROM history WHERE id=3",
    ],
)
def test_excludes_damaged_or_future_stores(case: Case, tmp_path: Path, sql: str) -> None:
    dest = tmp_path / "backup"
    with closing(sqlite3.connect(case.path, autocommit=True)) as db:
        db.execute(sql)
    before = case.path.read_bytes()
    with pytest.raises(CaseError):
        snapshots.create(case.path, dest)
    assert before == case.path.read_bytes()
    assert not dest.exists()


def test_space_and_copy_failure(
    case: Case, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved = tmp_path / "backup"
    dest = tmp_path / "copy"
    with pytest.raises(CaseError, match="reserve"):
        snapshots.create(case.path, saved, 2**42)
    assert not saved.exists()
    checksum = snapshots.create(case.path, saved)["sha256"]
    with pytest.raises(CaseError, match="reserve"):
        snapshots.restore(saved, dest, checksum, 2**42)
    assert not dest.exists()

    def stop(*args: object) -> None:
        raise OSError("volume full")

    with monkeypatch.context() as m:
        m.setattr(shutil, "copyfileobj", stop)
        with pytest.raises(OSError, match="volume full"):
            snapshots.restore(saved, dest, checksum)
    assert not dest.exists()
    assert not list(tmp_path.glob(".ml-stage-*"))
    assert snapshots.restore(saved, dest, checksum)["sha256"] == checksum


def test_no_visible_prefix_and_no_overwrite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = tmp_path / "report"

    def full(fd: int) -> None:
        assert not output.exists()
        raise OSError("insufficient space")

    with monkeypatch.context() as m:
        m.setattr(os, "fsync", full)
        with pytest.raises(OSError, match="space"):
            storage.write_private(output, b"input")
    assert not list(tmp_path.iterdir())
    with pytest.raises(FileExistsError), storage.staged_file(output) as stage:
        stage.write_bytes(b"pending")
        output.write_bytes(b"concurrent")
    assert output.read_bytes() == b"concurrent"


def test_bundle_cancellation_preserves_destination(tmp_path: Path) -> None:
    out = tmp_path / "job"
    with pytest.raises(KeyboardInterrupt), storage.staged_directory(out) as staged:
        staged.mkdir()
        storage.write_private(staged / "incomplete.json", b"{}")
        assert not out.exists()
        raise KeyboardInterrupt
    assert not list(tmp_path.iterdir())


def test_exit_before_publication_is_retryable(tmp_path: Path) -> None:
    script = """
import os
from pathlib import Path
from missing_light import storage
def stop(fd):
    os._exit(77)
storage.os.fsync=stop
storage.write_private(Path("result.json"), b"partial")
"""
    proc = subprocess.run([sys.executable, "-I", "-c", script], cwd=tmp_path, timeout=45)
    assert proc.returncode == 77
    output = tmp_path / "result.json"
    assert not output.exists()
    storage.write_private(output, b"complete")
    assert output.read_bytes() == b"complete"
