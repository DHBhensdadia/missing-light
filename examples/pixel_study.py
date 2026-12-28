"""Make a miniature TESS-like detector, the matching SAP and two controlled events."""

import sys
from pathlib import Path

from missing_light.demo_fields import profile as profile
from missing_light.demo_fields import stamp as generate

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply a new output directory.")
    generate(Path(sys.argv[1]))
