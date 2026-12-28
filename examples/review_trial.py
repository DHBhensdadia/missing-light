"""Create an offline paired review plan for the release example or another local study."""

import sys
from pathlib import Path

from missing_light.demo_review import plan as generate

if __name__ == "__main__":
    generate(Path(sys.argv[1]), Path(sys.argv[2]))
