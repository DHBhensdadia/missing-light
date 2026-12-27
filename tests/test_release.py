"""Exercise transfer boundaries using synthetic acceptance files."""

import hashlib
import importlib
import json
import os
from pathlib import Path
from types import ModuleType

import pytest

COMMIT = "a" * 40
VERSION = "1.2.3"


@pytest.fixture
def release(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    module = importlib.import_module("release")
    project = tmp_path / "checkout"
    project.mkdir()
    (project / "uv.lock").write_bytes(b"locked")
    monkeypatch.setattr(module, "ROOT", project)
    refs = {"--porcelain": "", "HEAD": COMMIT, "HEAD^{tree}": "b" * 40}
    monkeypatch.setattr(module, "git", lambda *args: refs[args[-1]])
    return module


def candidate(module: ModuleType, folder: Path, **changes: object) -> str:
    folder.mkdir()
    values = {"missing-light": VERSION}
    record = dict.fromkeys(module.FIELDS)
    files = {}
    for name in module.payload(VERSION) | {"tests.xml"}:
        p = folder / name
        p.write_bytes(b"private host" if name == "tests.xml" else name.encode())
        files[name] = module.sha(p)
    record.update(
        version=VERSION,
        commit=COMMIT,
        tree="b" * 40,
        lock_sha256=module.sha(module.ROOT / "uv.lock"),
        locked=values,
        installed=values,
        files=files,
        tools={str(n): {} for n in range(179)},
        tests=1,
    )
    record.update(changes)
    receipt = folder / "acceptance.json"
    receipt.write_text(json.dumps(record), encoding="utf-8")
    return hashlib.sha256(receipt.read_bytes()).hexdigest()


def test_public_files_are_explicit_and_keep_the_receipt(
    release: ModuleType, tmp_path: Path
) -> None:
    private, public = tmp_path / "accepted", tmp_path / "public"
    pin = candidate(release, private)
    release.prepare(private, public, pin, COMMIT, VERSION)
    assert {p.name for p in public.iterdir()} == {
        "acceptance.json",
        "SHA256SUMS",
        "atlas.html",
        "missing_light-1.2.3-py3-none-any.whl",
        "missing_light-1.2.3.tar.gz",
    }
    for path in public.iterdir():
        assert b"private host" not in path.read_bytes()
    lines = (public / "SHA256SUMS").read_text().splitlines()
    assert len(lines) == 4
    for row in lines:
        digest, name = row.split("  ")
        assert digest == hashlib.sha256((private / name).read_bytes()).hexdigest()
    release.inspect(public, pin, COMMIT, VERSION)
    with pytest.raises(ValueError, match="new release"):
        release.prepare(private, public, pin, COMMIT, VERSION)
    with pytest.raises(ValueError, match="new release"):
        release.prepare(private, release.ROOT / "out", pin, COMMIT, VERSION)
    with pytest.raises(ValueError, match="commit"):
        release.inspect(public, pin, "c" * 40, VERSION)
    with pytest.raises(ValueError, match="Receipt digest"):
        release.inspect(public, "0" * 64, COMMIT, VERSION)
    with pytest.raises(ValueError, match="final version"):
        release.inspect(public, pin, COMMIT, "1.2.3rc1")


@pytest.mark.parametrize("change", ["extra", "missing", "checksum", "wheel", "receipt", "link"])
def test_changed_transfer_is_refused(release: ModuleType, tmp_path: Path, change: str) -> None:
    source, dest = tmp_path / "source", tmp_path / "dest"
    pin = candidate(release, source)
    release.prepare(source, dest, pin, COMMIT, VERSION)
    if change == "extra":
        (dest / "tests.xml").write_bytes(b"private")
    elif change == "missing":
        (dest / "atlas.html").unlink()
    elif change == "checksum":
        (dest / "SHA256SUMS").write_bytes(b"made up")
    elif change == "wheel":
        next(dest.glob("*.whl")).write_bytes(b"different build")
    elif change == "receipt":
        (dest / "acceptance.json").write_bytes(b"{}")
    else:
        os.link(dest / "atlas.html", tmp_path / "other")
    with pytest.raises(ValueError):
        release.inspect(dest, pin, COMMIT, VERSION)


@pytest.mark.parametrize("fault", ["local", "tree", "lock", "report", "drift", "transfer"])
def test_unverified_files_never_promoted(
    release: ModuleType, tmp_path: Path, fault: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, dest = tmp_path / "source", tmp_path / "dest"
    changes = {"local": {"hostname": "private"}, "tree": {"tree": "c" * 40}}
    pin = candidate(release, source, **changes.get(fault, {}))
    if fault == "lock":
        (release.ROOT / "uv.lock").write_bytes(b"changed")
    elif fault == "report":
        (source / "tests.xml").write_bytes(b"new report")
    elif fault == "drift":
        monkeypatch.setattr(release, "git", lambda *_: "dirty")
    elif fault == "transfer":

        def broken_copy(src: Path, out: Path) -> None:
            out.write_bytes(b"truncated")

        monkeypatch.setattr(release.shutil, "copyfile", broken_copy)
    with pytest.raises(ValueError):
        release.prepare(source, dest, pin, COMMIT, VERSION)
    assert not dest.exists() and not list(tmp_path.glob(".release-*"))
