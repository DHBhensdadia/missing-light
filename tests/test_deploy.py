"""Local installation invariants, including a hard stop during a selection change."""

import hashlib
import importlib
import io
import json
import os
import subprocess
import sys
import tarfile
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
OLD = "1" * 64
NEW = "2" * 64


@pytest.fixture
def deploy(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(SCRIPTS))
    return importlib.import_module("deploy")


@pytest.fixture
def root(deploy: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    base = tmp_path / "private install"
    monkeypatch.setattr(deploy, "probe", lambda *_: {"passed": True})
    with deploy.registry(base, create=True) as db:
        for identity, version in [(OLD, "1"), (NEW, "2")]:
            name = "build-" + version
            folder = base / name
            folder.mkdir()
            (folder / "library").write_bytes(version.encode())
            db.execute(
                "INSERT INTO builds VALUES(?,?,?,?,?)",
                (identity, version, "a" * 40, name, deploy.seal(folder)),
            )
        assert deploy.status(base, db)["healthy"] is False
        deploy.switch(base, db, 0, OLD)
    return base


def test_staging_and_stale_selection_cannot_change_live_build(
    deploy: ModuleType, root: Path
) -> None:
    with deploy.registry(root) as client, deploy.registry(root) as other:
        seen = deploy.current(other)
        assert seen["generation"] == 1 and seen["selected"] == OLD
        with pytest.raises(ValueError, match="No previous"):
            deploy.switch(root, client, 1, None)
        with pytest.raises(ValueError, match="already active"):
            deploy.switch(root, client, 1, OLD)
        with pytest.raises(ValueError, match="Unknown build"):
            deploy.switch(root, client, 1, "not-registered")
        with pytest.raises(ValueError, match="already staged"):
            deploy.stage(root, client, root, NEW, False)
        assert deploy.current(client) == seen
        assert deploy.switch(root, client, 1, NEW)["previous"] == OLD
        with pytest.raises(ValueError, match="Selection changed"):
            deploy.switch(root, other, seen["generation"], OLD)
        assert deploy.current(other)["selected"] == NEW
        restored = deploy.switch(root, other, 2, None)
        assert restored["selected"] == OLD and restored["generation"] == 3
        with pytest.raises(ValueError, match="No previous"):
            deploy.switch(root, client, 3, None)
        assert [
            r[0] for r in client.execute("SELECT selected FROM selections ORDER BY generation")
        ] == [OLD, NEW, OLD]


def test_changed_files_block_activation_and_launch_but_allow_rollback(
    deploy: ModuleType, root: Path
) -> None:
    changed = root / "build-2" / "library"
    with deploy.registry(root) as db:
        changed.write_bytes(b"other")
        with pytest.raises(ValueError, match="contents changed"):
            deploy.switch(root, db, 1, NEW)
        assert deploy.status(root, db)["selected"] == OLD
        changed.write_bytes(b"2")
        deploy.switch(root, db, 1, NEW)
        (root / "build-2" / ".DS_Store").write_bytes(b"view preferences")
        assert deploy.status(root, db)["healthy"]
        (root / "build-2" / "extra").write_text("new")
        bad = deploy.status(root, db)
        assert not bad["healthy"] and bad["previous"] == OLD
        p = subprocess.run(
            [sys.executable, "-I", SCRIPTS / "deploy.py", root, "run", "--", "doctor"],
            capture_output=True,
        )
        assert p.returncode == 2 and b"contents changed" in p.stderr
        deploy.switch(root, db, 2, None)
        assert deploy.status(root, db)["healthy"]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX virtual environment layout")
def test_linux_library_alias_is_sealed_without_following_redirects(
    deploy: ModuleType, tmp_path: Path
) -> None:
    runtime = tmp_path / "runtime"
    library = runtime / "lib"
    library.mkdir(parents=True)
    module = library / "module.py"
    module.write_bytes(b"original")
    without_link = deploy.seal(tmp_path)
    alias = runtime / "lib64"
    alias.symlink_to("lib")
    expected = deploy.seal(tmp_path)
    assert expected != without_link
    module.write_bytes(b"changed")
    assert deploy.seal(tmp_path) != expected
    alias.unlink()
    alias.symlink_to("..")
    with pytest.raises(ValueError, match="redirected"):
        deploy.seal(tmp_path)
    alias.unlink()
    alias.symlink_to("lib")
    library.rename(runtime / "moved")
    with pytest.raises(ValueError, match="Missing"):
        deploy.seal(tmp_path)


def test_bad_fallback_and_failed_probe_keep_generation(
    deploy: ModuleType, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with deploy.registry(root) as db:
        deploy.switch(root, db, 1, NEW)
        before = deploy.current(db)

        def fail(*args: object) -> None:
            raise subprocess.TimeoutExpired("doctor", 30)

        monkeypatch.setattr(deploy, "probe", fail)
        with pytest.raises(subprocess.TimeoutExpired):
            deploy.switch(root, db, 2, None)
        assert deploy.current(db) == before and not db.in_transaction
        (root / "build-1" / "library").unlink()
        with pytest.raises(ValueError, match="contents changed"):
            deploy.switch(root, db, 2, None)
        assert deploy.current(db) == before


def test_process_death_before_commit_keeps_previous_selection(
    deploy: ModuleType, root: Path
) -> None:
    script = """
import os,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import deploy
base=Path(sys.argv[2])
deploy.probe=lambda *_: {}
with deploy.registry(base) as db:
    db.set_trace_callback(lambda statement: os._exit(72) if statement=="COMMIT" else None)
    deploy.switch(base,db,1,sys.argv[3])
"""
    p = subprocess.run([sys.executable, "-I", "-c", script, SCRIPTS, root, NEW], timeout=30)
    assert p.returncode == 72
    with deploy.registry(root) as db:
        before = deploy.status(root, db)
        assert before["selected"] == OLD and before["generation"] == 1
        assert deploy.switch(root, db, 1, NEW)["generation"] == 2


def test_unrelated_directory_and_wrong_registry_are_not_enrolled(
    deploy: ModuleType, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="new directory"), deploy.registry(tmp_path, create=True):
        pytest.fail("Adopted an arbitrary directory")
    assert not list(tmp_path.iterdir())
    root = tmp_path / "new"
    with deploy.registry(root, create=True) as db:
        db.execute("PRAGMA user_version=99")
    with pytest.raises(ValueError, match="Unknown installation"), deploy.registry(root):
        pytest.fail("Accepted an incompatible registry")
    if os.name == "posix":
        root.chmod(0o755)
        with pytest.raises(ValueError, match="private"), deploy.registry(root):
            pytest.fail("Accepted public permissions")


def bundle(path: Path) -> tuple[Path, Path]:
    path.mkdir()
    wheel = path / "missing_light-1.0.0-py3-none-any.whl"
    wheel.write_bytes(b"test")
    sdist = path / "missing_light-1.0.0.tar.gz"
    with tarfile.open(sdist, "w:gz") as tar:
        for filename, data in [
            ("uv.lock", b"locked"),
            ("pyproject.toml", b'[project]\nname="missing-light"\nversion="1.0.0"\n'),
        ]:
            entry = tarfile.TarInfo("missing_light-1.0.0/" + filename)
            entry.size = len(data)
            tar.addfile(entry, io.BytesIO(data))
    payload = dict(
        version="1.0.0",
        commit="d" * 40,
        tools=list(range(179)),
        tests=1,
        lock_sha256=hashlib.sha256(b"locked").hexdigest(),
        files={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (wheel, sdist)},
    )
    receipt = path / "acceptance.json"
    receipt.write_text(json.dumps(payload), encoding="utf-8")
    return receipt, wheel


@pytest.mark.parametrize("fault", ["receipt", "wheel", "archive", "lock", "install"])
def test_staging_failure_preserves_active_selection(
    deploy: ModuleType, root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    files = tmp_path / "artifacts"
    receipt, wheel = bundle(files)
    if fault == "lock":
        record = json.loads(receipt.read_bytes())
        record["lock_sha256"] = OLD
        receipt.write_text(json.dumps(record))
    expected = deploy.sha(receipt)
    if fault == "receipt":
        receipt.write_text("{}")
    if fault == "wheel":
        wheel.write_bytes(b"other")
    if fault == "archive":
        next(files.glob("*.tar.gz")).write_bytes(b"other")

    def stop(*args: object) -> None:
        assert fault == "install"
        raise OSError("volume full")

    monkeypatch.setattr(deploy, "install", stop)
    with deploy.registry(root) as db:
        before = deploy.status(root, db)
        with pytest.raises((ValueError, OSError), match=r"differs|lockfile|volume full"):
            deploy.stage(root, db, files, expected, False)
        assert deploy.status(root, db) == before
        assert not list(root.glob("inputs-*"))


def test_mismatched_runtime_and_failed_checks_rejected(
    deploy: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    p = SimpleNamespace(returncode=0, stdout=b'{"version":"wrong"}')
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: p)
    with pytest.raises(ValueError, match="identity"):
        deploy.probe(tmp_path, "1.0.0")
    p.returncode = 1
    with pytest.raises(ValueError, match="Runtime checks failed"):
        deploy.probe(tmp_path, "1.0.0")
