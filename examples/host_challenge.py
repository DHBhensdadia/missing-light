"""A controlled aperture change, a repeat, and a loss that varies between visits."""

import sys
from pathlib import Path

from missing_light.demo_fields import host as generate

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply a new output directory.")
    generate(Path(sys.argv[1]))
