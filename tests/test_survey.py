import json
from pathlib import Path

import pytest

from missing_light.cli import main
from missing_light.evidence import CaseError, Document, encode
from missing_light.seasons import compare_seasons
from missing_light.survey_context import stellar_profile, validation
from missing_light.survey_inventory import inventory

EXAMPLES = Path(__file__).parents[1] / "examples"


def table(tmp_path: Path, name: str, contents: str) -> Path:
    f = tmp_path / name
    f.write_text(contents, encoding="utf-8")
    return f


def test_sector_reprocessing_and_selection(tmp_path: Path) -> None:
    columns = "TICID,Camera,CCD\n"
    targets = table(
        tmp_path, "targets.csv", "# planned\n" + columns + "1,1,1\n2,1,2\n2,1,2\n4,1,1\n"
    )
    fast = table(tmp_path, "fast.csv", columns + "2,1,2\n")
    parent = table(
        tmp_path,
        "parent.csv",
        "TICID,Tmag,Radius,RA,Dec\n1,9,1,0,45\n2,8,,20,-30\n3,15,2,,\n5,,1,4,2\n",
    )
    name = "tess2019253231442-s0001-0000000000000001-0001-s_lc.fits"
    other = name.replace("0001-s_lc", "0002-s_lc")
    extra = name.replace("0001-0001-s", "0009-0001-s")
    archive = table(
        tmp_path,
        "files.txt",
        "\n".join([name, name, other, extra, name.replace("_lc", "_fast-lc")]),
    )
    audit = inventory(
        targets,
        archive,
        sector=1,
        cadence=120,
        processing="0001",
        parent=parent,
        other_cadence_targets=fast,
    )
    assert audit["expected"] == 3 and audit["repeated_targets"] == 1
    assert audit["archive"]["files_in_processing"] == 2
    assert audit["archive"]["repeated_lines"] == audit["archive"]["outside_scope"] == 1
    assert audit["archive"]["reprocessed"] == [1]
    assert audit["unrequested"] == [9] and audit["absent_from_index"] == [2, 4]
    assert audit["detectors"]["1/1"] == dict(expected=2, listed=1)
    sample = audit["selection"]
    assert sample["parent_ids"] == [1, 2, 3, 5] and sample["outside_parent"] == [4]
    assert sample["strata"]["Tmag"]["<10"]["selected_fraction"] == 1
    assert sample["strata"]["Tmag"][">=13"]["selected_fraction"] == 0
    assert sample["strata"]["Radius"]["missing"]["selected"] == 1
    assert sample["strata"]["sky"]["missing"]["parent"] == 1
    assert audit["other_cadence"]["strata"]["Tmag"]["<10"]["selected_fraction"] == 0.5
    assert inventory(targets, archive, sector=1, cadence=20, processing="0001")["selection"] is None
    assert (
        main(
            [
                "survey",
                "inventory",
                str(targets),
                str(archive),
                "--sector",
                "1",
                "--cadence",
                "120",
                "--processing",
                "0001",
                "--parent",
                str(parent),
            ]
        )
        == 0
    )
    archive.write_text("echo unknown", encoding="utf-8")
    with pytest.raises(CaseError, match="MAST"):
        inventory(targets, archive, sector=1, cadence=20, processing="0001")


@pytest.mark.parametrize("row", ["1,2,1,13", "2,1,9,8", "2,1,1,inf", "bad,2,3,4"])
def test_reject_bad_population(tmp_path: Path, row: str) -> None:
    t = table(tmp_path, "a", "TICID,Camera,CCD,Tmag\n1,1,1,13\n" + row)
    with pytest.raises(CaseError):
        inventory(t, t, sector=1, cadence=120, processing="0001")


def test_solution_bounds_and_separation(tmp_path: Path) -> None:
    data = EXAMPLES / "stellar.json"
    report = stellar_profile(data, 17, "photometry")
    value = report["solutions"]["photometry"]
    assert value["reported"]["density"] is None
    assert value["derived"]["density"]["value"] == pytest.approx(1.1 / 1.2**3, rel=1e-9)
    assert value["derived"]["density"]["low"] == pytest.approx(1 / 1.4**3, rel=1e-9)
    assert value["derived"]["density"]["high"] == pytest.approx(1.2 / 1.1**3, rel=1e-9)
    assert value["derived"]["luminosity"]["high"] == pytest.approx(
        1.4**2 * (5900 / 5772) ** 4, rel=1e-9
    )
    assert report["comparisons"]["spectrum"]["radius"]["disjoint"]
    alternate = stellar_profile(data, 17, "spectrum")["solutions"]["spectrum"]
    assert "mass" in alternate["missing"] and "density" not in alternate["derived"]
    assert alternate["derived"]["luminosity"]["high"] is None
    with pytest.raises(CaseError):
        stellar_profile(data, 18, "photometry")
    with pytest.raises(CaseError):
        stellar_profile(data, 17, "unknown")
    spec = json.loads(data.read_bytes())
    spec["solutions"][0]["estimates"]["radius"]["minus"] = 1.4
    with pytest.raises(CaseError):
        stellar_profile(table(tmp_path, "bad", encode(spec)), 17, "photometry")


def test_blind_gate_before_file_access(monkeypatch: pytest.MonkeyPatch) -> None:
    def deny(_path: Path) -> bool:
        pytest.fail("Unexpected file access")

    monkeypatch.setattr(Path, "exists", deny)
    assert validation(Path("secret"), 17, 2) == {"status": "withheld"}


def test_report_identity_and_sibling_signals(tmp_path: Path) -> None:
    stem = "tess2019255032927-s0001-s0002-0000000000000017"
    xml = tmp_path / (stem + "-00010_dvr.xml")
    assert validation(xml, 17, 2, reveal=True)["status"] == "missing_report"

    def signal(i: int) -> str:
        return (
            f'<dv:planetResults planetNumber="{i}">'
            f'<dv:planetCandidate planetNumber="{i}" epochTjd="{i}" '
            'orbitalPeriodInDays="3"/></dv:planetResults>'
        )

    header = (
        '<dv:dvTargetResults xmlns:dv="http://www.nasa.gov/2018/TESS/DV" '
        'ticId="17" planetCandidateCount="2">'
    )
    payload = header + signal(2) + signal(1) + "</dv:dvTargetResults>"
    xml.write_text(payload)
    pdf = b"%PDF-1.4\n%%EOF"
    (tmp_path / (stem + "-02-00011_dvs.pdf")).write_bytes(pdf)
    (tmp_path / (stem + "-01-00010_dvs.pdf")).write_bytes(pdf)
    info = validation(xml, 17, 2, reveal=True)
    assert info["summary"]["status"] == "missing" and info["search"]["epochTjd"] == "2"
    assert info["fit"] is None
    assert validation(xml, 17, 1, reveal=True)["summary"]["status"] == "present"
    assert validation(xml, 17, 3, reveal=True)["status"] == "missing_signal"
    with pytest.raises(CaseError):
        validation(xml, 18, 1, reveal=True)
    for content in (
        payload.replace('ticId="17"', 'ticId="18"'),
        payload.replace(signal(2), signal(1)),
        "<!DOCTYPE bad>" + payload,
        "<broken>",
    ):
        xml.write_text(content)
        with pytest.raises(CaseError):
            validation(xml, 17, 1, reveal=True)


def planted(name: str, start: int, level: int) -> Document:
    data: Document = json.loads((EXAMPLES / "window.json").read_bytes())
    # Offset the JD origin to exercise the exact inter-season join.
    data.update(observation=name, reference_jd=str(2457000 + start), samples=[])
    for i in range(360):
        delta = (i % 100) - 50
        loss = 0.012 if abs(delta) <= 3 else 0
        noise = (i % 7 - 3) * 0.00005
        data["samples"].append(
            dict(
                time=f"{i // 100}.{i % 100:02}",
                row=i,
                cadence=i,
                quality=int(i == 30),
                flux=level * (1 - loss + noise),
            )
        )
    return data


def test_clock_recovery_and_conflicts(tmp_path: Path) -> None:
    a = planted("north", 0, 1000)
    b = planted("south", 20, 4000)
    p = table(tmp_path, "a", encode(a))
    q = table(tmp_path, "b", encode(b))

    def trial(paths: list[Path], periods: list[str]) -> Document:
        return compare_seasons(paths, "2457000", ["0.5"], periods, "1.44")

    data = trial([p, p, q], ["0.997", "1", "1.003"])
    assert data["best_indices"] == [1]
    assert data["inputs"]["north"]["duplicates"] == 360
    assert data["inputs"]["north"]["used"] == 359
    fit = data["trials"][1]["seasons"]
    for name, level in [("north", 1000), ("south", 4000)]:
        assert fit[name]["baseline"] == pytest.approx(level, rel=0.0001)
        assert fit[name]["loss_ppm"] == pytest.approx(12000, abs=25)
        assert fit[name]["noise_rms"] == pytest.approx(level * 0.0001, rel=0.05)
    assert fit["south"]["cycles"] == [20, 21, 22, 23]
    assert trial([p, q], ["1", "1.0"])["status"] == "ambiguous"
    assert trial([p, q], ["1000"])["status"] == "unsupported"
    flat = planted("flat", 0, 1000)
    for row in flat["samples"]:
        row["flux"] = 1000
    constant = table(tmp_path, "flat1", encode(flat))
    flat.update(observation="also flat", reference_jd="2457020")
    result = trial([constant, table(tmp_path, "flat2", encode(flat))], ["1"])
    assert result["status"] == "no_improvement" and not result["best_indices"]
    a["samples"][3]["flux"] += 2
    with pytest.raises(CaseError, match="Conflicting"):
        trial([p, table(tmp_path, "conflict", encode(a)), q], ["1"])
    for change in (dict(target="other"), dict(reference_jd="2457000"), dict(flux_unit="other")):
        with pytest.raises(CaseError):
            trial([p, table(tmp_path, "wrong", encode({**b, **change}))], ["1"])
    assert (
        main(
            [
                "survey",
                "seasons",
                str(p),
                str(q),
                "--reference-jd",
                "2457000",
                "--epoch",
                "0.5",
                "--period-days",
                "1",
                "--duration-hours",
                "1.44",
            ]
        )
        == 0
    )
