"""Generate simulated follow studies for the workspace and command line."""

import sys
from pathlib import Path

from missing_light.demo_follow import NAMES as NAMES
from missing_light.demo_follow import prepare as prepare
from missing_light.demo_follow import returns as returns
from missing_light.demo_follow import signal as signal

if __name__ == "__main__":
    if len(sys.argv) == 2:
        prepare(Path(sys.argv[1]))
    else:
        returns(Path(sys.argv[1]), Path(sys.argv[2]))
