"""Generate visits using equal-area samples on the occulting disk."""

import sys
from pathlib import Path

from missing_light.demo_validation import simulate as simulate
from missing_light.demo_validation import visits as generate

if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Supply a new directory.")
    generate(Path(sys.argv[1]))
