"""Generate simulated visits with known contacts, aperture dilution and one flare."""

import sys
from pathlib import Path

from missing_light.demo_review import visits as generate

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply a new directory.")
    generate(Path(sys.argv[1]))
