"""Generate disjoint simulated systems with partial, separate reference labels."""

import sys
from pathlib import Path

from missing_light.demo_review import classes as generate

if __name__ == "__main__":
    generate(Path(sys.argv[1]))
