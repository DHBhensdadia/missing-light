"""Two-epoch simulation with a deliberately reversed faint-star centroid signal."""

import sys
from pathlib import Path

from missing_light.demo_review import replay as generate
from missing_light.demo_review import write as write

if __name__ == "__main__":
    generate(Path(sys.argv[1]))
