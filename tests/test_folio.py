"""Relocated measurement replay, external table readers and sealed teaching rounds."""

import json
import subprocess
import sys
from io import BytesIO
from pathlib import Path

import pytest
from astropy.io.votable import parse_single_table  # type: ignore[import-untyped]

from missing_light import snapshots
from missing_light.cli import main
from missing_light.evidence import CaseError, Document, digest
from missing_light.folio_case import build, packed, verify
from missing_light.folio_practice import advance, exercise, grade, packet, teach
from missing_light.folio_tables import survey
from missing_light.partitions import partition, project
from missing_light.reference import Collection

EXAMPLES = Path(__file__).parents[1] / "examples"


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    work = tmp_path_factory.mktemp("folio")
    for script, args in [
        ("contact_trial", ["observations"]),
        ("folio_trial", ["observations", "lesson"]),
        ("release_trial", ["release"]),
    ]:
        subprocess.run(
            [sys.executable, "-I", str(EXAMPLES / (script + ".py")), *args], cwd=work, check=True
        )
    return work


def get(path: Path) -> Document:
    value: Document = json.loads(path.read_bytes())
    return value


def payload(path: Path) -> Document:
    markup = path.read_text(encoding="utf-8")
    result: Document = json.loads(markup.split('id="data">')[1].split("</script>")[0])
    return result


def request() -> Document:
    return dict(
        signal="Demo.A-1",
        kind="simulation",
        author="Astronomer",
        reason="Initial </script><img> review",
        origin="fixed",
        clock=["2457001", "2.004", "3"],
        state="auto",
        host=None,
    )


def test_move_chain_replay_and_rivals(data: Path, tmp_path: Path) -> None:
    initial = tmp_path / "initial"
    first = build(data / "observations/triangle.json", initial, request())
    new = tmp_path / "new"
    next_request = request() | dict(reason="Check a missing baseline")
    second = build(data / "lesson/triangle.json", new, next_request, initial)
    assert first["revisions"] == 1 and second["revisions"] == 2
    target = tmp_path / "copy"
    new.rename(target)
    original = verify(initial, first["sha256"])
    current = verify(target, second["sha256"])
    assert current["history"][0] == original["history"][0]
    assert current["history"][1]["meta"]["parent"] == original["latest"]
    assert current["history"][1]["meta"]["request"] == next_request
    for i in ("v01", "v02"):
        page = target / i / "report.html"
        fit = get(target / i / "fit.json")
        assert payload(page)["fit"] == fit
        assert "</script><img>" not in page.read_text(encoding="utf-8")
        assert str(data) not in page.read_text(encoding="utf-8")
    e = get(target / "v01/fit.json")["events"][0]
    assert e["usable"] and len(e["covariance"]) == 7
    assert {"trend", "transit", "V eclipse"} <= {v["kind"] for v in e["alternatives"]}
    assert all(len(v["model"]) == e["count"] for v in e["alternatives"])
    assert get(target / "v02/fit.json")["aggregate"] is None
    with pytest.raises(CaseError, match="digest"):
        verify(target, first["sha256"])
    record = get(target / "manifest.json")
    record["history"][1]["meta"]["parent"] = None
    (target / "manifest.json").write_bytes(packed(record))
    with pytest.raises(CaseError, match="chain"):
        verify(target)


def test_reject_changed_files_even_with_new_checksum(tmp_path: Path, data: Path) -> None:
    out = tmp_path / "test"
    build(data / "observations/triangle.json", out, request())
    manifest = out / "manifest.json"
    book = get(manifest)
    current = book["history"][0]
    page = out / "v01/report.html"
    page.write_bytes(b"wrong")
    with pytest.raises(CaseError, match="Changed file"):
        verify(out)
    current["files"]["report.html"] = digest(page.read_bytes())
    manifest.write_bytes(packed(book))
    with pytest.raises(CaseError, match="Derived output"):
        verify(out)
    fitfile = out / "v01/fit.json"
    fit = get(fitfile)
    fit["events"][0]["model"][2] += 1
    fitfile.write_bytes(packed(fit))
    stamp = digest(fitfile.read_bytes())
    current["files"]["fit.json"] = current["meta"]["fit_sha256"] = stamp
    manifest.write_bytes(packed(book))
    with pytest.raises(CaseError, match="did not reproduce"):
        verify(out)
    spec = out / "v01/spec.json"
    source = get(spec)
    source["sources"][0]["table"] = "../untrusted.json"
    spec.write_bytes(packed(source))
    with pytest.raises(CaseError, match="bundled"):
        verify(out)


def test_identity_no_overwrite_and_partial_failure(tmp_path: Path, data: Path) -> None:
    first = tmp_path / "first"
    other = tmp_path / "second"
    spec = data / "observations/triangle.json"
    build(spec, first, request())
    with pytest.raises(CaseError, match="new output"):
        build(spec, first, request())
    with pytest.raises(CaseError, match="preserve target"):
        build(spec, other, request() | dict(signal="other"), first)
    with pytest.raises(CaseError, match="simulation"):
        build(spec, other, request() | dict(kind="observation"))
    with pytest.raises(CaseError, match="trial clock"):
        build(spec, other, request() | dict(clock=["2457001", "0", "3"]))
    assert not other.exists()
    with pytest.raises(CaseError, match="outside"):
        build(spec, first / "bad", request(), first)
    (first / "v01/events.xml").unlink()
    with pytest.raises(CaseError, match="contents"):
        verify(first)


def test_typed_tables_preserve_gaps_masks_and_time(data: Path, tmp_path: Path) -> None:
    spec = get(data / "observations/triangle.json")
    raw = get(data / "observations/triangle-0.json")
    raw["observation"] = "A & B <λ>"
    raw["samples"][0].update(cadence=2**60 + 7, flux=None)
    raw["samples"][1].update(time=None)
    raw["samples"][2].update(quality=8)
    raw["samples"][3].update(time="0.754861111111110001")
    spec["sources"][0].update(mask=[4])
    (tmp_path / "triangle-0.json").write_bytes(packed(raw))
    (tmp_path / "spec.json").write_bytes(packed(spec))
    output = tmp_path / "case"
    build(tmp_path / "spec.json", output, request())
    tab = parse_single_table(str(output / "v01/exposures.xml"), verify="exception")
    a = tab.array
    assert len(a) == 360 and a["cadence"][0] == 2**60 + 7
    assert a["ref_jd_tdb"][0] == "2457000" and a["observation"][0] == raw["observation"]
    assert a["offset_text"][3] == "0.754861111111110001"
    assert a["raw_flux"].mask[0] and a["offset"].mask[1]
    assert a["quality"][2] == 8 and a["masked"][4]
    assert a["retained"][:5].tolist() == [False, False, False, True, False]
    assert a["relative_ppm"].mask[:5].tolist() == [True, True, True, False, True]
    units = {col.name: col.unit for col in tab.fields}
    assert str(units["exposure"]) == "s" and str(units["offset"]) == "d"
    assert units["relative_ppm"].scale == 1e-6
    events = parse_single_table(str(output / "v01/events.xml"), verify="exception")
    assert events.array["signal_id"][0] == "Demo.A-1"
    assert str(next(k.unit for k in events.fields if k.name == "duration")) == "h"


def test_survey_avoids_false_precision_and_labels(data: Path, tmp_path: Path) -> None:
    doc = get(data / "release/current.json")
    doc["records"] = doc["records"][:2]
    doc["records"][0]["catalogue"]["fraction"] = None
    path = tmp_path / "small"
    path.write_bytes(packed(doc))
    tab = parse_single_table(BytesIO(survey(path)), verify="exception")
    assert "truth" not in tab.array.dtype.names and "review" not in tab.array.dtype.names
    assert tab.array["host_fraction"].mask.tolist() == [True, False]
    assert tab.array["signal_id"].tolist() == [r["id"] for r in doc["records"]]
    assert tab.array["release_sha256"][1] == digest(path.read_bytes())


def response(page: Document, choice: str, reason: str) -> Document:
    return dict(
        mode="practice-return",
        lesson=page["lesson"],
        step=page["step"],
        check=page["check"],
        answers=[
            dict(ticket=c["ticket"], decision=choice, reason=reason, note="Measured coverage")
            for c in page["cards"]
        ],
    )


def test_quarantined_lesson_and_sealed_rounds(data: Path, tmp_path: Path) -> None:
    case = tmp_path / "example"
    source = data / "lesson"
    ref = source / "reference.json"
    build(source / "triangle.json", case, request())
    course = tmp_path / "course"
    teach(ref, source / "tables", [case], course)
    page = payload(course / "window.html")
    assert set(page["cards"][0]) == {"ticket", "points", "width", "counts"}
    assert "Simulation triangle" not in (course / "window.html").read_text(encoding="utf-8")
    answer = response(page, "defer", "flanks")
    path = tmp_path / "answer"
    second = tmp_path / "second.html"
    path.write_bytes(packed(answer | dict(step=1)))
    with pytest.raises(CaseError, match="first"):
        advance(course, path, second)
    path.write_bytes(packed(answer | dict(check="stale")))
    with pytest.raises(CaseError, match="matching"):
        advance(course, path, second)
    assert not second.exists()
    path.write_bytes(packed(answer))
    advance(course, path, second)
    recovered = tmp_path / "recovered.html"
    advance(course, path, recovered)
    assert recovered.read_bytes() == second.read_bytes()
    backup = tmp_path / "course-backup"
    restored = tmp_path / "restored"
    restored.mkdir()
    receipt = snapshots.create(course / "instructor.db", backup)
    assert receipt["store"] == "practice"
    snapshots.restore(backup, restored / "instructor.db", receipt["sha256"])
    regenerated = tmp_path / "regenerated.html"
    advance(restored, path, regenerated)
    assert regenerated.read_bytes() == second.read_bytes()
    path.write_bytes(packed(response(page, "proceed", "both")))
    with pytest.raises(CaseError, match="sealed"):
        advance(course, path, tmp_path / "changed.html")
    page = payload(second)
    assert set(page["cards"][0]) == {"ticket", "crossings", "times", "diagnostics"}
    path.write_bytes(packed(response(page, "defer", "single")))
    final = tmp_path / "feedback.html"
    advance(course, path, final)
    score = payload(final)
    assert score["earned"] == score["possible"] == 2
    assert score["cards"][0]["source"]["kind"] == "simulation"


def test_practice_blocked_from_blind_projection(data: Path, tmp_path: Path) -> None:
    src = data / "lesson"
    source = get(src / "reference.json")
    rec = source["observations"][-1]
    rec["neighbors"] = ["Simulation train"]
    for other in source["observations"][:-1]:
        other["known"] = False
    ref = tmp_path / "ref.json"
    ref.write_bytes(packed(source))
    book = Collection.parse(ref.read_bytes())
    assert partition(book)["counts"]["quarantine"] == 6
    with pytest.raises(CaseError, match="quarantined"):
        project(book, "train-0", (src / "tables/train-0.json").read_bytes())
    rec["known"] = False
    ref.write_bytes(packed(source))
    assert partition(Collection.parse(ref.read_bytes()))["counts"]["blind"] == 6
    case = tmp_path / "case"
    build(src / "triangle.json", case, request())
    with pytest.raises(CaseError, match="known"):
        teach(ref, src / "tables", [case], tmp_path / "invalid")
    assert not (tmp_path / "invalid").exists()


@pytest.mark.parametrize(
    ("count", "status", "key", "action"),
    [
        (1, "need two measured events", "single", "defer"),
        (2, "two times only", "pair", "defer"),
        (3, "linear fit", "repeat", "proceed"),
        (4, "timing tension", "tension", "defer"),
    ],
)
def test_practice_credit_requires_reason(count: int, status: str, key: str, action: str) -> None:
    fit = dict(
        events=[
            dict(usable=True, cycle=i, day=i, timing=dict(day=i, sigma_days=0.001))
            for i in range(count)
        ],
        trial=dict(hours=2),
        target="Demo",
        rows=[],
        clock=dict(
            status=status,
            primary=dict(
                status=status,
                chi2=50 if count == 4 else 1,
                residuals=[dict(z=5 if count == 4 else 1)],
            ),
        ),
    )
    card = exercise(fit, dict(request=request()), "receipt")
    lesson = dict(lesson="exercise", cards=[card])
    page = packet(lesson, 1)
    assert grade(lesson, 1, response(page, action, key))[0]["credit"] == 1
    assert (
        grade(lesson, 1, response(page, action, "pair" if key != "pair" else "single"))[0]["credit"]
        == 0
    )
    changed = response(page, action, key)
    changed["answers"][0]["ticket"] = "another"
    with pytest.raises(CaseError, match="ticket"):
        grade(lesson, 1, changed)


def test_cli_errors_are_machine_readable(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["folio", "verify", str(tmp_path), "--json"]) == 2
    assert "error" in json.loads(capsys.readouterr().out)
