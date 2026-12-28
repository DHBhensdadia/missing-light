"""Generate simulated night studies for the workspace and command line."""

import sys
from pathlib import Path

from missing_light.demo_night import prepare as prepare

if __name__ == "__main__":
    prepare(Path(sys.argv[1]))
