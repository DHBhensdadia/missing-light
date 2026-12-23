import io
from pathlib import Path
from typing import Any

import pytest
from astropy.io import fits  # type: ignore[import-untyped]

from missing_light.cli import main
from missing_light.evidence import CaseError, Document, Observation
from missing_light.fits_source import integrity
from missing_light.flux_pair import compare_flux
from missing_light.ingestion import ingest
from missing_light.linked import Clock
from missing_light.survey_inventory import inventory


def file(
    *,
    pixels: bool = False,
    corrected: list[float] | None = None,
    ids: tuple[int, ...] = (1, 2, 3),
    checksum: bool = True,
    primary: Document | None = None,
    headers: Document | None = None,
    times: list[float] | None = None,
    flag: int = 0,
) -> bytes:
    n = len(ids)
    root = fits.PrimaryHDU()
    root.header.update(
        {
            "TELESCOP": "TESS",
            "TICID": 123,
            "SECTOR": 4,
            "CAMERA": 1,
            "CCD": 2,
            "DATA_REL": 73,
            "PROCVER": "spoc-5.0.96",
            **(primary or {}),
        }
    )

    def col(name: str, form: str, values: Any, unit: str | None = None) -> Any:
        return fits.Column(name=name, format=form, array=values, unit=unit)

    columns = [
        col("TIME", "D", times or [k / 100 for k in ids], "d"),
        col("CADENCENO", "J", ids),
        col("QUALITY", "J", [flag] + [0] * (n - 1)),
        col("TIMECORR", "E", [0.02] * n, "d"),
    ]
    if not pixels:
        columns.extend(
            [col("SAP_FLUX", "E", [4] * n, "e-/s"), col("SAP_FLUX_ERR", "E", [1] * n, "e-/s")]
        )
    if corrected is not None:
        columns.extend(
            [
                col("PDCSAP_FLUX", "E", corrected, "e-/s"),
                col("PDCSAP_FLUX_ERR", "E", [1] * n, "e-/s"),
            ]
        )
    hdu = fits.BinTableHDU.from_columns(columns, name="PIXELS" if pixels else "LIGHTCURVE")
    hdu.header.update(
        {
            "TICID": 123,
            "TIMESYS": "TDB",
            "TIMEREF": "SOLARSYSTEM",
            "BJDREFI": 2457000,
            "BJDREFF": 0.0,
            "TIMEUNIT": "d",
            "TIMEDEL": 0.01,
            "TIMEPIXR": 0.5,
            **(headers or {}),
        }
    )
    buffer = io.BytesIO()
    fits.HDUList([root, hdu]).writeto(buffer, checksum=checksum)
    return buffer.getvalue()


def test_fits_checksum_states_and_changes() -> None:
    original = file()
    assert [c["status"] for c in integrity(original)["checks"]] == ["verified", "verified"]
    absent = file(checksum=False)
    assert all(c["status"] == "absent" for c in integrity(absent)["checks"])
    with fits.open(io.BytesIO(original)) as hdus:
        data = hdus[1].fileinfo()["datLoc"]
    altered = bytearray(original)
    altered[data + 7] ^= 1
    result = integrity(bytes(altered))["checks"][1]
    assert result["status"] == "invalid" and result["whole"] is result["data"] is False
    assert ingest(bytes(altered), flux="SAP_FLUX").prepared is None
    header = bytearray(original)
    header[header.index(b"spoc-") + 5] = ord("6")
    assert integrity(bytes(header))["checks"][0]["status"] == "invalid"
    assert integrity(original)["checks"][1]["status"] == "verified"
    with pytest.raises(CaseError):
        integrity(original[:-100])


def test_missing_checksum_does_not_erase_datasum() -> None:
    raw = bytearray(file())
    start = raw.rindex(b"CHECKSUM=")
    raw[start : start + 80] = b" " * 80
    check = integrity(bytes(raw))["checks"][1]
    assert check["status"] == "data_only" and check["data"] and check["whole"] is None


def test_pair_by_cadence_and_handle_joint_missingness() -> None:
    raw = file(times=[0.01, float("nan"), 0.03])
    pixels = file(pixels=True, ids=(3, 2, 1), times=[0.03, float("nan"), 0.01])
    result = ingest(raw, pixels=pixels, flux="SAP_FLUX")
    assert result.prepared
    obs = Observation.parse(result.prepared)
    assert obs.sample(1).time == "0.01"
    assert obs.sample(2).time is None
    assert [r["pixel_row"] for r in result.report["rows"]] == [2, 1, 0]
    assert result.report["rows"][0]["timecorr_days"] != 0
    assert result.report["fits"]["pixels"]["issues"] == []


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"ids": (1, 3)}, "missing pixel"),
        ({"ids": (1, 2, 3, 4)}, "missing light curve"),
        ({"times": [0.01, 0.02, 0.031]}, "time mismatch"),
        ({"flag": 4}, "quality mismatch"),
    ],
)
def test_pair_disagreements_preserved(change: dict[str, Any], reason: str) -> None:
    result = ingest(file(), pixels=file(pixels=True, **change), flux="SAP_FLUX")
    assert result.prepared is None
    assert result.report["fits"]["pixels"]["issues"][0]["reason"] == reason


@pytest.mark.parametrize(
    "change",
    [
        {"ids": (1, 1)},
        {"primary": {"CAMERA": 4}},
        {"headers": {"TIMEPIXR": 0}},
        {"headers": {"TIMEREF": "LOCAL"}},
        {"headers": {"TIMEZERO": 1}},
        {"headers": {"TIMESYS": "UTC"}},
    ],
)
def test_invalid_counterpart(change: dict[str, Any]) -> None:
    with pytest.raises(CaseError):
        ingest(file(), pixels=file(pixels=True, **change), flux="SAP_FLUX")


def test_personal_fits_mapping_and_header_conflicts() -> None:
    m = dict(
        columns={
            "time": "TIME",
            "flux": "SAP_FLUX",
            "error": "SAP_FLUX_ERR",
            "cadence": "CADENCENO",
            "quality": "QUALITY",
        },
        unit="e-/s",
        kind="flux",
        target="TIC:123",
        observation="test",
        product="table",
        release="1",
        release_notes="trial",
        cadence_s=864,
        exposure_s=800,
        extension="LIGHTCURVE",
        clock="BTJD_TDB",
        stamp="middle",
    )
    assert ingest(file(), mapping=m).prepared
    for change in [
        dict(unit="relative"),
        dict(clock="BJD_TDB"),
        dict(clock="JD_UTC"),
        dict(stamp="end"),
        dict(extension="not-a-table"),
    ]:
        with pytest.raises(CaseError):
            ingest(file(), mapping={**m, **change})
    assert not ingest(file(), mapping={**m, "clock": "unknown"}).prepared
    conflicts: list[Document] = [dict(BJDREF=0), dict(TIMEOFFS=1), dict(TREFPOS="TOPOCENTER")]
    for header in conflicts:
        with pytest.raises(CaseError, match="clock"):
            ingest(file(headers=header), mapping=m)


def test_paired_flux_preserves_gaps_and_uses_common_support(tmp_path: Path) -> None:
    path = tmp_path / "sample.fits"
    ids = tuple(range(90, 111))
    corrected = [10 if 99 <= i <= 101 else 20 for i in ids]
    path.write_bytes(
        file(ids=ids, corrected=[float("nan"), *corrected[1:]], headers={"PDCMETHD": "example"})
    )
    result = compare_flux(path, Clock("1", "2", "1.2", 3), 10000)
    assert result["counts"]["common"] == 20
    e = result["events"][0]
    assert e["state"] == "PDCSAP only"
    assert e["delta_ppm"] == pytest.approx(500000)
    assert e["rows"][0]["sap"] == 4 and e["rows"][0]["sap_ppm"] is None
    assert e["pdc"]["counts"] == e["sap"]["counts"] == dict(pre=5, center=3, post=6)
    assert e["sap"]["baseline"] == 4 and e["pdc"]["baseline"] == 20
    assert result["corrections"]["PDCMETHD"] == "example"
    assert compare_flux(path, Clock("1", "2", "1.2"), 0)["events"][0]["state"] == "unsupported"
    report = tmp_path / "view.html"
    args = [
        "survey",
        "flux",
        str(path),
        "--epoch",
        "1",
        "--period-days",
        "2",
        "--duration-hours",
        "1.2",
        "--minimum",
        "3",
        "--threshold-ppm",
        "10000",
        "--html",
        str(report),
    ]
    assert main(args) == 0
    html = report.read_text(encoding="utf-8")
    assert 'id="curve"' in html and "@DATA@" not in html
    assert main(args) == 2 and report.read_text(encoding="utf-8") == html
    path.write_bytes(file())
    with pytest.raises(CaseError):
        compare_flux(path, Clock("1", "2", "1.2"), 0)


def test_separate_local_releases_and_detector_disagreement(tmp_path: Path) -> None:
    targets = tmp_path / "targets.csv"
    targets.write_text("TICID,Camera,CCD\n123,1,2\n")
    listing = tmp_path / "listing.txt"
    listing.write_text("tess2019253231442-s0004-0000000000000123-0123-s_lc.fits")
    files = []
    for i, primary in enumerate(({}, {"DATA_REL": 74}, {"CCD": 4})):
        f = tmp_path / f"{i}.fits"
        f.write_bytes(file(primary=primary, headers={"TIMEDEL": 120 / 86400}))
        files.append(f)
    audit = inventory(
        targets,
        listing,
        sector=4,
        cadence=120,
        processing="0123",
        local=[*files, files[0]],
        release=73,
    )
    local = audit["local"]
    assert local["accepted_ids"] == local["reprocessed"] == [123]
    assert local["unique_files"] == 3
    assert [f["reasons"] for f in local["files"]] == [
        [],
        ["other_release"],
        ["detector_mismatch"],
        ["duplicate"],
    ]
