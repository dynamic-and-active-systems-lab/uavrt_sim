"""Every hand-entered fact the Cumbria dataset is built from, with its source.

Nothing in this file is computed. The build script (build_dataset.py) reads the raw logs and
derives everything else; the facts here are the ones that came from a notebook, a spreadsheet or
a person, so each carries a note saying where.

Paths: the raw logs stay in Michael Shafer's OneDrive. Set UAVRT_FLIGHT_DATA to the folder
FLIGHT_TESTING_DATA if it is mounted somewhere else, and UAVRT_POSTFLIGHT_PY to the folder holding
readpulsetable.py if uavrt_postflight is not at ~/Developer/uavrt/uavrt_postflight.
"""

import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.dirname(HERE)  # validation/cumbria/

DATA_ROOT = os.environ.get(
    "UAVRT_FLIGHT_DATA",
    os.path.expanduser(
        "~/Library/CloudStorage/OneDrive-NorthernArizonaUniversity/FLIGHT_TESTING_DATA"),
)
POSTFLIGHT_PY = os.environ.get(
    "UAVRT_POSTFLIGHT_PY", os.path.expanduser("~/Developer/uavrt/uavrt_postflight/python"))

# The pulse-log reader this dataset was built with: uavrt_postflight commit 4844f61
# ("docs: document the signal floor and the phase 1 status"), file python/readpulsetable.py.
# build_dataset.py warns if the file on disk has a different hash.
READER_COMMIT = "4844f61228ba8f9e7c70c4b2d27e94a7374cfa9b"
READER_SHA256 = "e5cccc5ece26a3fd23f838ec858b7effd670dd7ed15622343e1c3d6bbbfd1173"

DAY_DIR = "2025-11-21-Cumbria-Day5-Fri"
PX4_DIR = "2026-11-29-PX4_LOG_ARCHIVE"

# The three flights of the same scan at 200, 300 and 400 ft, from one launch point.
# Source: Michael's field notebook, 2025-11-21, entries 3, 4 and 5 ("Moved another location to
# get better vantage. Did scan flight. Launch @ 54.327917, -2.970628. Flight @ 200 ft." /
# "Same scan as last but @ 300 ft" / "Same scan as last but @ 400 ft"), in
# 2025-11-25-Cumbria-Processing/Scan from 2025-11-25 08_42_21 AM.pdf, pages 9 and 10.
# The pulse log, PX4 log and Pi log folder of each were matched by time: the PX4 logs' GPS
# start times (11:09, 13:06, 14:12 UTC) and the pulse logs' file names (local time, which is UTC
# in November in England), and the Pi folder names by the Pi's own (wrong) clock matching the
# pulse logs' first time stamps.
FLIGHTS = [
    {
        "flight_id": "cumbria-2025-11-21-200ft",
        "notebook_entry": 3,
        "survey_altitude_ft": 200,
        "pulse_log": DAY_DIR + "/HERELINK_LOGS/Pulse-2025-11-21-11-08-41-149.csv",
        "px4_log": PX4_DIR + "/log_178_2025-11-21-04-22-18.ulg",
        "pi_log_dir": DAY_DIR + "/DRONE_LOGS/Logs-Detectors-2025-11-19_20-37-58",
    },
    {
        "flight_id": "cumbria-2025-11-21-300ft",
        "notebook_entry": 4,
        "survey_altitude_ft": 300,
        "pulse_log": DAY_DIR + "/HERELINK_LOGS/Pulse-2025-11-21-13-05-56-134.csv",
        "px4_log": PX4_DIR + "/log_179_2025-11-21-06-21-06.ulg",
        "pi_log_dir": DAY_DIR + "/DRONE_LOGS/Logs-Detectors-2025-11-19_21-08-15",
    },
    {
        "flight_id": "cumbria-2025-11-21-400ft",
        "notebook_entry": 5,
        "survey_altitude_ft": 400,
        "pulse_log": DAY_DIR + "/HERELINK_LOGS/Pulse-2025-11-21-14-12-30-177.csv",
        "px4_log": PX4_DIR + "/log_180_2025-11-21-07-27-06.ulg",
        "pi_log_dir": DAY_DIR + "/DRONE_LOGS/Logs-Detectors-2025-11-19_21-33-39",
    },
]

# Launch point written in the notebook for entries 3 to 5 (same page as above). MapLog.xlsx
# (2025-11-25-Cumbria-Processing/MAPPING/, sheet Record, 2025-11-21 order 4) has -2.970625.
NOTEBOOK_LAUNCH = {"lat_deg": 54.327917, "lon_deg": -2.970628}

# Two physical tags, each heard by two detectors: one set for the tag's 1.505 s pulse interval
# (the "primary" detector) and one set for a 1.000 s interval. Detector settings are in each Pi
# folder's detector_<id>.config. Tag names follow MapLog.xlsx sheet NameFreqs (TestTagA 173.705,
# TestTagB 173.874).
TAGS = {
    "A": {"nominal_frequency_hz": 173.705e6, "primary_id": 40, "secondary_id": 41},
    "B": {"nominal_frequency_hz": 173.874e6, "primary_id": 42, "secondary_id": 43},
}
TAG_NAME_BY_ID = {40: "A", 41: "A", 42: "B", 43: "B"}
PRIMARY_IDS = (40, 42)
SECONDARY_IDS = (41, 43)
DETECTOR_INTERPULSE_S = {40: 1.505, 41: 1.000, 42: 1.505, 43: 1.000}

# Converting the detector's noise level to dBm/Hz at the receiver input, Airspy Mini at gain 21:
#   noise_dbm_per_hz = 10*log10(noise_psd) - 59.81
# Source: uavrt hub, tools/analysis/pulse_log_noise.py (hub commit 24e4bef), from the
# 2026-11-18 bench calibration with a signal generator at 160.1725 MHz
# (testing/2026-11-18-bench-mini-vs-hf/README.md). Same gain setting as these flights; 13 MHz
# lower in frequency.
NOISE_CAL_DB = -59.81

# A secondary-detector pulse within this many seconds of a primary-detector pulse is the same
# physical pulse. The detectors time-stamp the same pulse within a few milliseconds of each other.
SAME_PULSE_WINDOW_S = 0.1
