"""Generate two simulated noise backgrounds with gaps for a development trial."""

import sys
from pathlib import Path

from missing_light.demo_validation import trial as generate

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply a new directory.")
    generate(Path(sys.argv[1]))
