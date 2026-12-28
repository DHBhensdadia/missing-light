"""Two mock surveys with a selection trough and an intrinsic deficit."""

import sys
from pathlib import Path

from missing_light.demo_validation import block as block
from missing_light.demo_validation import survey as make

if __name__ == "__main__":
    make(Path(sys.argv[1]))
