"""Two simulated detectors with a shared disturbance, leaked dips and a remote clock."""

import sys
from pathlib import Path

from missing_light.demo_fields import clock as clock
from missing_light.demo_fields import shared as generate

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply a new directory.")
    generate(Path(sys.argv[1]))
