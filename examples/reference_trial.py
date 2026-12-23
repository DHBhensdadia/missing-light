"""Write a small, fully synthetic evaluation exercise in a new directory."""

import json
import sys
from hashlib import sha256
from pathlib import Path
from typing import Any

type Data = dict[str, Any]


def write(path: Path, data: Data) -> str:
    raw = (json.dumps(data, indent=2) + "\n").encode()
    with path.open("xb") as output:
        output.write(raw)
    return sha256(raw).hexdigest()


def generate(directory: Path) -> None:
    directory.mkdir(parents=True)
    records = []
    for index in range(4):
        target = f"star-{index}"
        key = f"series-{index}"
        samples = []
        for row in range(481):
            # Half-hour sampling. The final series has two distinct imposed clocks.
            flux = 1000 + ((row * 7 + index) % 11 - 5) / 10
            if index == 3:
                if row % 96 in (23, 24, 25):
                    flux -= 3
                if row % 144 in (47, 48, 49):
                    flux -= 6
            samples.append(
                {"row": row, "cadence": row, "time": f"{row / 48:.15f}", "flux": flux, "quality": 0}
            )
        table = write(
            directory / f"{key}.json",
            {
                "target": target,
                "observation": key,
                "product": "synthetic",
                "release": "1",
                "release_notes": "Illustrative signals only",
                "source_sha256": None,
                "time_scale": "TDB",
                "reference_jd": "2457000",
                "flux_column": "flux",
                "flux_unit": "counts",
                "samples": samples,
            },
        )
        records.append(
            {
                "id": key,
                "target": target,
                "sector": index + 1,
                "start_bjd": "2457000",
                "end_bjd": "2457010",
                "known": False,
                "sha256": table,
                "neighbors": [],
                "parents": [],
            }
        )

    early = {
        "source": "simulated study",
        "available": "2020-01-01",
        "disposition": "CP",
        "host": "star-3",
    }
    correction = {
        "source": "simulated reassessment",
        "available": "2021-01-01",
        "disposition": "FP",
        "host": None,
    }
    signals = []
    alerts = []
    for name, epoch, period in [("a", "2457000.5", "2"), ("b", "2457001", "3")]:
        clock = {"period_days": period, "epoch_bjd": epoch}
        signals.append(
            {
                "id": name,
                "target": "star-3",
                **clock,
                "duration_hours": "1.5",
                "available": "2020-01-01",
                "source": "synthetic clock",
                "claims": [early] if name == "a" else [early, correction],
            }
        )
        alerts.append({"id": f"alert-{name}", "observation": "series-3", **clock, "planet": True})
    snapshot = write(
        directory / "study.json",
        {
            "schema": 1,
            "captured": "2022-01-01",
            "as_of": "2022-01-01",
            "first_blind_sector": 4,
            "clock": "BJD_TDB",
            "observations": records,
            "signals": signals,
        },
    )
    write(directory / "alerts.json", {"snapshot": snapshot, "role": "blind", "alerts": alerts})


if __name__ == "__main__":
    generate(Path(sys.argv[1]))
