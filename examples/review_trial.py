"""Create an offline paired review plan for the release example or another local study."""

import json
import sys
from pathlib import Path


def generate(source: Path, output: Path) -> None:
    release = json.loads(source.read_bytes())
    records = sorted(release["records"], key=lambda r: r["id"])
    plan = dict(
        reviewers=["North", "South"],
        adjudicator="Meridian",
        as_of=release["date"],
        seed=3001,
        limit=24,
        minutes=300,
        random=8,
        minimum_value=1,
        products=[],
        min_ambiguity=0.0,
        due_by=None,
        items={},
    )
    for i, r in enumerate(records):
        plan["items"][r["id"]] = dict(
            minutes=4 + i % 5,
            deadline=release["date"] if i % 11 == 0 else None,
            value=i % 6,
            access="private" if i % 17 == 0 else "team",
        )
    with output.open("x", encoding="utf-8") as out:
        json.dump(plan, out, allow_nan=False, indent=2)


if __name__ == "__main__":
    generate(Path(sys.argv[1]), Path(sys.argv[2]))
