"""Generate simulated short-cadence observations for the offline survey walkthrough."""

import json
import sys
from pathlib import Path

import numpy as np
from astropy.io import fits  # type: ignore[import-untyped]

from missing_light.ingestion import ingest


def series(path: Path, sector: int, start: int, baseline: int) -> None:
    # Four days at two minutes per exposure. Only the second window is all flagged.
    i = np.arange(4 * 720)
    phase = i % 720 - 360
    depth = np.where(abs(phase) <= 22, 0.012, 0)
    pattern = (i % 13 - 6) * 0.00004
    simple = baseline * (1 + pattern - depth)
    corrected = 1.2 * baseline * (1 + pattern - depth * np.where(i < 720, 0.5, 1))
    flags = np.where((i >= 720) & (i < 1440), 8, 0)
    root = fits.PrimaryHDU()
    root.header.update(
        TELESCOP="TESS",
        TICID=17,
        SECTOR=sector,
        CAMERA=1,
        CCD=2,
        DATA_REL=1,
        PROCVER="spoc-simulated",
        SIMDATA=True,
    )
    cols = [
        fits.Column(name="TIME", format="D", unit="d", array=start + i / 720),
        fits.Column(name="CADENCENO", format="J", array=i),
        fits.Column(name="QUALITY", format="J", array=flags),
        fits.Column(name="TIMECORR", format="E", unit="d", array=np.zeros_like(i)),
    ]
    for name, values in (("SAP_FLUX", simple), ("PDCSAP_FLUX", corrected)):
        cols.append(fits.Column(name=name, format="E", unit="e-/s", array=values))
        cols.append(fits.Column(name=name + "_ERR", format="E", unit="e-/s", array=np.ones_like(i)))
    hdu = fits.BinTableHDU.from_columns(cols, name="LIGHTCURVE")
    hdu.header.update(
        TICID=17,
        TIMESYS="TDB",
        TIMEREF="SOLARSYSTEM",
        BJDREFI=2457000,
        BJDREFF=0.0,
        TIMEUNIT="d",
        TIMEDEL=1 / 720,
        TIMEPIXR=0.5,
        PDCMETHD="simulated",
    )
    fits.HDUList([root, hdu]).writeto(path, checksum=True)
    data = ingest(path.read_bytes())
    if data.prepared is None:
        raise RuntimeError(data.report["blockers"])
    path.with_suffix(".json").write_bytes(data.prepared)


def generate(directory: Path) -> None:
    directory.mkdir(parents=True)
    series(directory / "early.fits", 1, 0, 1000)
    series(directory / "late.fits", 2, 20, 4000)
    # A flat comparison target makes a completed null fit distinct from a missing result.
    for stem in ("early", "late"):
        table = json.loads((directory / f"{stem}.json").read_bytes())
        table["target"] = "Simulated dip"
        (directory / f"{stem}-dip.json").write_text(json.dumps(table), encoding="utf-8")
        table.update(
            target="Simulated flat star",
            source_sha256=None,
            product="Constant flux control",
            release_notes="Synthetic control",
        )
        for sample in table["samples"]:
            sample["flux"] = 1000.0
        (directory / f"{stem}-flat.json").write_text(json.dumps(table), encoding="utf-8")
    grid = dict(
        reference="2457000",
        epochs=["0.5"],
        periods=["0.997", "1", "1.003"],
        duration_hours="1.44",
        minimum=3,
    )
    targets = [
        dict(tables=[f"early{suffix}.json", f"late{suffix}.json"], exclude=[], grid=grid)
        for suffix in ("-dip", "-flat")
    ]
    (directory / "jobs.json").write_text(
        json.dumps(dict(targets=targets), indent=2), encoding="utf-8"
    )
    header = "TICID,Camera,CCD\n"
    report = "tess2019255032927-s0001-s0001-0000000000000017-00001_dvr.xml"
    files = {
        "targets.csv": header + "17,1,2\n18,2,1\n",
        "fast.csv": header + "17,1,2\n",
        "parent.csv": "TICID,Tmag,Radius,RA,Dec\n17,9,1,0,42\n18,8,,20,-12\n19,14,2,100,40\n",
        "files.txt": "tess2019253231442-s0001-0000000000000017-0001-s_lc.fits\n",
        report: '<dv:dvTargetResults xmlns:dv="http://www.nasa.gov/2018/TESS/DV" ticId="17" '
        'planetCandidateCount="1" simData="true"><dv:planetResults planetNumber="1">'
        '<dv:planetCandidate planetNumber="1" epochTjd="0.5" orbitalPeriodInDays="1"/>'
        "</dv:planetResults></dv:dvTargetResults>\n",
    }
    for name, body in files.items():
        (directory / name).write_text(body, encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply a new output directory.")
    generate(Path(sys.argv[1]))
