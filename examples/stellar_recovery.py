"""Build a synthetic blended field with short-period injections and a null roster."""

import sys
from pathlib import Path

from missing_light.demo_validation import controls as controls
from missing_light.demo_validation import sensitivity as generate

if __name__ == "__main__":
    generate(Path(sys.argv[1]))
