"""Make a controlled survey with a deliberately harder cut, a mixture shift and late delivery."""

import sys
from pathlib import Path

from missing_light.demo_review import release as generate
from missing_light.demo_review import save as save

if __name__ == "__main__":
    generate(Path(sys.argv[1]))
