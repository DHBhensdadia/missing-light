"""Write an independent pair of small synthetic manifests for missing-light views."""

import argparse
from pathlib import Path

from missing_light.demo_review import orbit as create

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    create(parser.parse_args().directory)
