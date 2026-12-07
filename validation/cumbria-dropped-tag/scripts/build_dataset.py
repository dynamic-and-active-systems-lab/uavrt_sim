#!/usr/bin/env python3
"""Build the Cumbria dropped-tag validation dataset from the raw flight logs.

The facts are in config.py; the method is shared with the Ponui dataset, in
validation/ponui/scripts/foundtag.py. Writes pulses.csv, secondary_detector_pulses.csv,
unconfirmed_pulses.csv, tracks.csv, flights.yaml and SHA256SUMS into
validation/cumbria-dropped-tag/.

Usage:
  python build_dataset.py           build and overwrite the files
  python build_dataset.py --check   build into a temporary folder and compare byte for byte
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(HERE, "..", "..", "ponui", "scripts"))
import config  # noqa: E402  (this folder's config.py, first on the path)
import foundtag  # noqa: E402

if __name__ == "__main__":
    sys.exit(foundtag.main(config, sys.argv[1:]))
