"""Generate simulated joint studies for the workspace and command line."""

import sys
from pathlib import Path

from missing_light.demo_joint import example as example

if __name__ == "__main__":
    example(Path(sys.argv[1]))
