"""A controlled aperture change, a repeat, and a loss that varies between visits."""

import json
import sys
from pathlib import Path


def generate(root: Path) -> None:
    root.mkdir()

    def write(name: str, record: dict) -> None:
        (root / (name + ".json")).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")

    def visit(
        name: str, sector: int, day: int, mask: str, rates: list[float], rotate: bool = False
    ) -> dict:
        xy = [(4.0, 4.0), (5.0, 4.5), (3.8, 3.6)]
        response = {}
        for host, rate, (x, y) in zip(["Target", "Neighbour", "Faint"], rates, xy, strict=True):
            response[host] = [rate, 8 - y, x] if rotate else [rate, x, y]
        return dict(
            visit=name,
            sector=sector,
            mid_jd=str(day),
            mask=mask,
            response=response,
            covariance=[[2500, 25, -10], [25, 16, 0.5], [-10, 0.5, 16]],
        )

    def model(
        name: str,
        host: str,
        family: str,
        weight: float,
        limit: float,
        lo: float,
        hi: float,
        b: float,
        j: float,
    ) -> dict:
        return dict(
            name=name,
            host=host,
            family=family,
            prior=weight,
            constraint=limit,
            k_min=lo,
            k_max=hi,
            impact=b,
            brightness=j,
        )

    wide = [8000.0, 1980.0, 20.0]
    train = visit("discovery", 1, 2459000, "wide", wide)
    train["observed"] = [1000.0, 0.2, 0.1]
    designs = [
        visit("rotated", 2, 2459030, "core", [7200.0, 798.4, 1.6], True),
        visit("repeat", 3, 2459060, "wide", wide),
        visit("east", 4, 2459090, "east", [4500.0, 1900.0, 8.0]),
    ]
    cfg = dict(
        target="Target",
        source="Simulated diluted events",
        band="T",
        simulated=True,
        period_days=2.5,
        calibration="Faint",
        sigma_mag=0.30,
        training=train,
        designs=designs,
        scenarios=[
            model("Planet on target", "Target", "planet", 0.52, 1, 0.015, 0.05, 0.2, 0),
            model("Grazing binary", "Target", "binary", 0.10, 0.5, 0.12, 0.34, 1.115, 0.8),
            model(
                "Bound eclipsing pair",
                "Neighbour",
                "hierarchical",
                0.12,
                0.7,
                0.035,
                0.123,
                0.5,
                0.7,
            ),
            model("Background eclipse", "Faint", "background", 0.26, 1, 0.5, 0.92, 0.05, 0.05),
        ],
    )
    write("study", cfg)
    # Keep every measurement separate from the design file.
    for filename, idx, data in [
        ("rotated", 0, [100.0, -0.05, 0.03]),
        ("repeat", 1, [1000.0, 0.2, 0.1]),
        ("changed", 1, [1650.0, 0.35, 0.15]),
        ("gap", 2, None),
        ("contradiction", 0, [3000.0, 25.0, -40.0]),
    ]:
        future = designs[idx]
        record = {k: future[k] for k in ("visit", "sector", "mid_jd", "mask")}
        write(
            filename,
            dict(
                **record,
                target="Target",
                band="T",
                simulated=True,
                source="Synthetic independent visit",
                observed=data,
            ),
        )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply a new output directory.")
    generate(Path(sys.argv[1]))
