"""Refuse to sign off on missing evidence or altered distribution contents."""

import base64
import hashlib
import importlib
import io
import json
import tarfile
from collections import Counter
from pathlib import Path
from types import ModuleType
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def candidate(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    return importlib.import_module("accept_candidate")


def test_skipped_result_fails_acceptance(candidate: ModuleType, tmp_path: Path) -> None:
    report = tmp_path / "results.xml"
    report.write_text(
        '<testsuite><testcase classname="tests.t" name="test_run[1]"/>'
        '<testcase classname="tests.t" name="test_run[2]"><skipped/></testcase></testsuite>',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match=r"skipped test t\.test_run"):
        candidate.test_counts(report)


def test_all_scientific_claims_require_evidence(candidate: ModuleType) -> None:
    groups = json.loads((ROOT / "scripts/acceptance.json").read_bytes())
    from missing_light.atlas_cli import workspace
    from missing_light.cli import command_parser

    data = workspace(command_parser()).split('id="catalog" type="application/json">')[1]
    book = json.loads(data.split("</script>")[0])
    counts = Counter(t for g in groups for _, *refs in g["tools"].values() for t in refs)
    assert len(candidate.coverage(groups, book, counts)) == 179
    with pytest.raises(ValueError, match="duplicate"):
        candidate.coverage(groups + groups[:1], book, counts)
    with pytest.raises(ValueError, match="Incomplete"):
        candidate.coverage(groups[:-1], book, counts)
    counts.pop(next(iter(counts)))
    with pytest.raises(ValueError, match="Missing test"):
        candidate.coverage(groups, book, counts)


def test_source_archive_cannot_redirect_writes(candidate: ModuleType, tmp_path: Path) -> None:
    archive = tmp_path / "source.tar"
    with tarfile.open(archive, "w") as tar:
        info = tarfile.TarInfo("../external")
        info.size = 1
        tar.addfile(info, io.BytesIO(b"x"))
    with pytest.raises(ValueError, match="archive member"):
        candidate.unpack(archive, tmp_path / "extract")
    assert not (tmp_path / "external").exists()


@pytest.mark.parametrize("fault", ["record", "changed", "extra", "missing"])
def test_wheel_requires_exact_inventory_and_bytes(
    candidate: ModuleType, tmp_path: Path, fault: str
) -> None:
    wheel = tmp_path / "missing_light-1-py3-none-any.whl"
    info = "missing_light-1.dist-info/"
    source = "missing_light/__init__.py"
    files = {info + name: b"text" for name in ("METADATA", "WHEEL", "entry_points.txt")}
    files[source] = b"changed" if fault == "changed" else b"original"
    expected = {"src/" + source: hashlib.sha256(b"original").hexdigest()}
    rows = []
    with ZipFile(wheel, "w") as out:
        for name, raw in files.items():
            digest = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
            if fault == "record" and name == source:
                digest = "wrong"
            if fault != "missing" or name != source:
                rows.append(f"{name},sha256={digest},{len(raw)}\n")
            out.writestr(name, raw)
        if fault == "extra":
            out.writestr("untracked", b"unexpected")
        out.writestr(info + "RECORD", "".join(rows) + info + "RECORD,,\n")
    with pytest.raises(ValueError, match=r"inventory|RECORD|differs"):
        candidate.check_wheel(wheel, expected, "1")
