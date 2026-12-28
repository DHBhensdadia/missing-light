"""Generate a blended eclipse, a variable field and two catalogue challenges."""

import sys
from pathlib import Path

from missing_light.demo_fields import localization as generate

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply a new output directory.")
    generate(Path(sys.argv[1]))
