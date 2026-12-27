"""Local disclosure boundaries using only disposable scientific records."""

import os
import sqlite3
import stat
import sys
from pathlib import Path

import pytest

from missing_light.cli import main
from missing_light.evidence import MAX_BYTES, CaseError, decode, read_input, read_regular
from missing_light.import_cli import _file
from missing_light.job_plan import load, write_new
from missing_light.job_store import store
from missing_light.storage import database, write_private
from missing_light.training_plan import load as load_training

EXAMPLES = Path(__file__).parents[1] / "examples"


@pytest.mark.skipif(os.name != "posix", reason="POSIX permission bits")
def test_private_even_with_permissive_mask(tmp_path: Path) -> None:
    original = os.umask(0)
    try:
        folder = tmp_path / "night"
        source = EXAMPLES / "night.csv"
        before = source.read_bytes()
        assert (
            main(
                [
                    "ingest",
                    "read",
                    str(source),
                    "--map",
                    str(EXAMPLES / "night.json"),
                    "--exclude",
                    "3=cloud",
                    "--save",
                    str(folder),
                ]
            )
            == 0
        )
        assert source.read_bytes() == before
        assert (folder / "source.csv").read_bytes() == before
        assert (folder / "table.json").is_file()
        assert main(["atlas", str(tmp_path / "atlas.html")]) == 0
        write_new(tmp_path / "request.json", b"{}")
        with store(tmp_path / "run.sqlite") as db:
            assert db.execute("PRAGMA trusted_schema").fetchone() == (0,)
        assert stat.S_IMODE(folder.stat().st_mode) == 0o700
        for file in tmp_path.rglob("*"):
            if file.is_file():
                assert stat.S_IMODE(file.stat().st_mode) == 0o600, file.name
    finally:
        current = os.umask(original)
    assert current == 0


def test_existing_file_is_untouched(tmp_path: Path) -> None:
    output = tmp_path / "night.html"
    write_private(output, "Flux Δ\n")
    before = output.stat()
    with pytest.raises(FileExistsError):
        write_private(output, b"next")
    assert output.read_bytes() == "Flux Δ\n".encode()
    assert output.stat().st_mode == before.st_mode


def test_reopen_no_implicit_creation_and_read_only(tmp_path: Path) -> None:
    path = tmp_path / "run #1 %20.sqlite"
    with pytest.raises(CaseError), database(path):
        pass
    assert not path.exists()
    with database(path, create=True) as db, db:
        db.execute("CREATE TABLE log (event TEXT)")
        db.execute("INSERT INTO log VALUES ('first')")
    with database(path, readonly=True) as db:
        assert db.execute("SELECT * FROM log").fetchall() == [("first",)]
        with pytest.raises(sqlite3.OperationalError):
            db.execute("DELETE FROM log")
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.skipif(sys.platform == "win32", reason="Link creation can require privileges")
def test_redirected_inputs_and_stores_are_refused(tmp_path: Path) -> None:
    regular = tmp_path / "original"
    regular.write_bytes(b"123")
    link = tmp_path / "alias"
    link.symlink_to(regular)
    for reader in (read_input, _file):
        with pytest.raises(CaseError, match="regular"):
            reader(link)
    with pytest.raises(CaseError), store(link):
        pass
    with pytest.raises(FileExistsError):
        write_private(link, b"new")
    assert regular.read_bytes() == b"123"

    directory = tmp_path / "job"
    directory.mkdir()
    alias = tmp_path / "copy"
    alias.symlink_to(directory, target_is_directory=True)
    for loader in (load, load_training):
        with pytest.raises(CaseError, match="directory"):
            loader(alias)
    (directory / "request.json").symlink_to(regular)
    with pytest.raises(CaseError, match="regular"):
        load_training(directory)
    missing = tmp_path / "missing"
    broken = tmp_path / "broken"
    broken.symlink_to(missing)
    with pytest.raises((CaseError, FileExistsError)), store(broken):
        pass
    assert not missing.exists()


def test_database_needs_a_single_name(tmp_path: Path) -> None:
    path = tmp_path / "one"
    with store(path):
        pass
    alias = tmp_path / "two"
    alias.hardlink_to(path)
    with pytest.raises(CaseError), store(alias):
        pass


def test_input_boundaries(tmp_path: Path) -> None:
    with pytest.raises(CaseError):
        read_input(tmp_path)
    path = tmp_path / "data"
    path.write_bytes(b"123")
    assert read_regular(path, 3) == b"123"
    with pytest.raises(CaseError, match="exceeds"):
        read_regular(path, 2)
    with path.open("wb") as stream:
        stream.truncate(MAX_BYTES + 1)
    with pytest.raises(CaseError, match="exceeds"):
        read_input(path)
    assert decode("1.25e-2") == 0.0125
    for raw in ("1e400", "-1e400", "NaN", "Infinity", '{"n":1,"n":2}'):
        with pytest.raises(CaseError):
            decode(raw)
