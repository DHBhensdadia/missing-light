"""Write a small, fully synthetic evaluation exercise in a new directory."""

import sys
from pathlib import Path

from missing_light.demo_validation import cohort as generate
from missing_light.demo_validation import write as write

if __name__ == "__main__":
    generate(Path(sys.argv[1]))
