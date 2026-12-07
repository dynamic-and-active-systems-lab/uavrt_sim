#!/usr/bin/env python3
"""Build the Ponui found-tag validation dataset from the raw flight logs.

The facts are in config.py and the method in foundtag.py, which the Cumbria dropped-tag dataset
shares. Writes pulses.csv, secondary_detector_pulses.csv, unconfirmed_pulses.csv, tracks.csv,
flights.yaml and SHA256SUMS into validation/ponui/.

Usage:
  python build_dataset.py           build and overwrite the files
  python build_dataset.py --check   build into a temporary folder and compare byte for byte
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402
import foundtag  # noqa: E402

if __name__ == "__main__":
    sys.exit(foundtag.main(config, sys.argv[1:]))
