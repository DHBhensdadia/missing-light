"""Prepare a teaching roster from the generated contact examples."""

import hashlib
import json
import sys
from decimal import Decimal
from pathlib import Path


def prepare(visits: Path, output: Path) -> None:
    tables = output / "tables"
    tables.mkdir(parents=True)
    records = []
    for name in ("train", "triangle"):
        plan = json.loads((visits / (name + ".json")).read_bytes())
        for i, item in enumerate(plan["sources"]):
            key = f"{name}-{i}"
            raw = (visits / (key + ".json")).read_bytes()
            obs = json.loads(raw)
            if obs["product"] != "synthetic" or obs["target"] != "Simulation " + name:
                raise ValueError("Expected the generated contact examples only.")
            ref = Decimal(obs["reference_jd"])
            dates = [ref + Decimal(s["time"]) for s in obs["samples"]]
            (tables / (key + ".json")).write_bytes(raw)
            records.append(
                dict(
                    id=key,
                    sector=i + 1,
                    target=obs["target"],
                    known=True,
                    start_bjd=format(min(dates), "f"),
                    end_bjd=format(max(dates), "f"),
                    sha256=hashlib.sha256(raw).hexdigest(),
                    neighbors=[],
                    parents=[],
                )
            )
            item["table"] = "tables/" + key + ".json"
        if name == "triangle":
            # Retain the dip but deliberately remove the preceding baseline.
            plan["sources"][0]["mask"] = list(range(140))
        (output / (name + ".json")).write_text(json.dumps(plan), encoding="utf-8")
    snapshot = dict(
        schema=1,
        captured="2026-01-01",
        as_of="2026-01-01",
        clock="BJD_TDB",
        first_blind_sector=1,
        observations=records,
        signals=[],
    )
    (output / "reference.json").write_text(json.dumps(snapshot), encoding="utf-8")


if __name__ == "__main__":
    prepare(Path(sys.argv[1]), Path(sys.argv[2]))
