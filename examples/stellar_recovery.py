"""Build a synthetic blended field with short-period injections and a null roster."""

import json
import runpy
import sys
from pathlib import Path
from random import Random

from astropy.io import fits


def controls() -> dict:
    rng = Random(519)
    roster = [dict(id=str(i), regime="short" if i < 4 else "long") for i in range(8)]
    replicas = []
    for run in range(32):
        common = rng.random() < 0.25
        peaks = []
        for i in range(8):
            shared = common and i in (1, 2, 6)
            score = 8 + 2 * rng.random() if shared else 3 + abs(rng.gauss(0, 1.5))
            peaks.append(
                dict(search=str(i), event="shared" if shared else f"local-{i}", score=score)
            )
        replicas.append(dict(id=str(run), peaks=peaks))
    return dict(
        source="Synthetic maxima with occasional shared detector excursions",
        sector=1,
        thresholds=[5, 7, 9, 11],
        searches=roster,
        replicas=replicas,
    )


def generate(root: Path) -> None:
    runpy.run_path(str(Path(__file__).with_name("pixel_study.py")))["generate"](
        root, loss=0, companion_rate=2600
    )
    # Reuse the synthetic noisy images at a slower simulated cadence.
    with fits.open(root / "blend-tp.fits") as hdus:
        pixels = hdus["PIXELS"]
        pixels.data["TIME"] = 2000 + (pixels.data["TIME"] - 2000) * 4
        pixels.header["TIMEDEL"] = 1 / 120
        for hdu in hdus:
            hdu.add_checksum(when="Synthetic example")
        hdus.writeto(root / "field.fits")
    study = json.loads((root / "blend.json").read_bytes())
    study.update(pixels="field.fits", light=None, hours=6, masks=[])
    (root / "field.json").write_text(json.dumps(study, indent=2), encoding="utf-8")
    cells = [
        [p, k, 12]
        for p in [0.3, 0.4, 0.5, 0.7, 0.9]
        for k in [0.015, 0.03, 0.06, 0.12, 0.28]
        if (p, k) != (0.9, 0.28)
    ]
    cells.append([0.9, 0.35, 3])
    plan = dict(
        study="field.json",
        seed=2205,
        exposure_s=600,
        inject_sigma=0.72,
        search=dict(periods=[i / 100 for i in range(25, 96)], hours=1, threshold=6, capacity=2),
        queue=[10, 7],
        survey=controls(),
        slices=[
            dict(star="Target", impact=0.2, density=4, activity_ppm=320, cells=cells),
            dict(
                star="Companion",
                impact=0.2,
                density=5,
                activity_ppm=740,
                cells=[[p, k, 10] for p in [0.3, 0.4, 0.5] for k in [0.06, 0.16, 0.28]],
            ),
            dict(
                star="Target",
                impact=1.04,
                density=4,
                activity_ppm=320,
                cells=[[0.4, k, 10] for k in [0.03, 0.12, 0.18]],
            ),
        ],
    )
    (root / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")


if __name__ == "__main__":
    generate(Path(sys.argv[1]))
