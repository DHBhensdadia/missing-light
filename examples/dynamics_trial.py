"""Generate simulated dynamics studies for the workspace and command line."""

import sys
from pathlib import Path

from missing_light.demo_dynamics import EPOCH as EPOCH
from missing_light.demo_dynamics import OFFSETS as OFFSETS
from missing_light.demo_dynamics import PERIODS as PERIODS
from missing_light.demo_dynamics import binary_flux as binary_flux
from missing_light.demo_dynamics import crossings as crossings
from missing_light.demo_dynamics import example as example

if __name__ == "__main__":
    example(Path(sys.argv[1]))
