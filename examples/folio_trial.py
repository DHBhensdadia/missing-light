"""Prepare a teaching roster from the generated contact examples."""

import sys
from pathlib import Path

from missing_light.demo_review import lesson as prepare

if __name__ == "__main__":
    prepare(Path(sys.argv[1]), Path(sys.argv[2]))
