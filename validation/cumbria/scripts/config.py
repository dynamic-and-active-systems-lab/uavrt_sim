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
        "kind": "survey",
        "primary_ids": (40, 42),
    },
    {
        "flight_id": "cumbria-2025-11-21-300ft",
        "notebook_entry": 4,
        "survey_altitude_ft": 300,
        "pulse_log": DAY_DIR + "/HERELINK_LOGS/Pulse-2025-11-21-13-05-56-134.csv",
        "px4_log": PX4_DIR + "/log_179_2025-11-21-06-21-06.ulg",
        "pi_log_dir": DAY_DIR + "/DRONE_LOGS/Logs-Detectors-2025-11-19_21-08-15",
        "kind": "survey",
        "primary_ids": (40, 42),
    },
    {
        "flight_id": "cumbria-2025-11-21-400ft",
        "notebook_entry": 5,
        "survey_altitude_ft": 400,
        "pulse_log": DAY_DIR + "/HERELINK_LOGS/Pulse-2025-11-21-14-12-30-177.csv",
        "px4_log": PX4_DIR + "/log_180_2025-11-21-07-27-06.ulg",
        "pi_log_dir": DAY_DIR + "/DRONE_LOGS/Logs-Detectors-2025-11-19_21-33-39",
        "kind": "survey",
        "primary_ids": (40, 42),
    },
    # The day's first flight, which Michael describes as a straight distance against signal
    # strength test. Notebook, 2025-11-21 (same scan, page 9): "Launching from Graythwaite
    # @ 54.323921, -2.970614" / "1) Scan over test tags 173.705, 173.874 / Jess has positions".
    # The pulse log and the Pi folder were matched as for the surveys: the Pi folder's name
    # (the Pi's clock at the start of the session, 2025-11-19 19:46:19) is 4 s before the pulse
    # log's first time stamp. Logged heights: one leg at 200 ft, then one at 400 ft.
    # NO PX4 LOG: the archive has no log for this flight. The only other 2025-11-21 morning log,
    # log_177, starts at 09:56:28 UTC, after this pulse log ends; it is a 90 s hop to 7 m from
    # the same launch point that ends in a low-battery failsafe, which fits notebook entry 2,
    # "Photo flight no antenna or detectors for Jess". So, for this flight only:
    #   - UTC comes from the session start (see SESSION_START below), not a track fit;
    #   - the take-off height above sea level is log_177's PX4 home height (px4_home_log);
    #   - the track and the unconfirmed pulses' positions come from the pulse log itself.
    {
        "flight_id": "cumbria-2025-11-21-range-line",
        "notebook_entry": 1,
        "altitudes_ft": (200, 400),
        "pulse_log": DAY_DIR + "/HERELINK_LOGS/Pulse-2025-11-21-09-35-00-804.csv",
        "px4_log": None,
        "px4_home_log": PX4_DIR + "/log_177_2025-11-21-02-59-44.ulg",
        "pi_log_dir": DAY_DIR + "/DRONE_LOGS/Logs-Detectors-2025-11-19_19-46-19",
        "kind": "range_line",
        "primary_ids": (40, 42),
        "notebook_launch": {"lat_deg": 54.323921, "lon_deg": -2.970614},
    },
    # The day's last flight, from a third launch point about 2 km southwest of the tags.
    # Notebook, 2025-11-21 (page 10): "Drove to 54.312693, -2.9847120 to do popup. Charged
    # batteries but rain started. Rain let off enough" / "6) Popup to 400 ft. Got sig. Did a
    # few circles and then flew away to check range. Could lose sig from stronger tag
    # @ 2.17 km. Got weaker tag but intermittently." PX4 log_181 armed at 15:32:57 UTC, 12 s
    # after the pulse log's file-name time; the Pi folder name is the Pi's clock at the session
    # start. Notebook coordinates read by eye from the scan.
    # THE TAGS PULSED EVERY 1.007 s ON THIS FLIGHT, NOT 1.505 s: the detectors set for 1.000 s
    # (ids 41, 43) heard an unbroken train on each tag's own frequency, and the 1.505 s detectors
    # (40, 42) heard 9 and 44 pulses (checks.py, section 10). The primary detector is the one set
    # for the tag's real interval (README), so on this flight it is 41 and 43.
    {
        "flight_id": "cumbria-2025-11-21-long-range",
        "notebook_entry": 6,
        "altitudes_ft": (400,),
        "pulse_log": DAY_DIR + "/HERELINK_LOGS/Pulse-2025-11-21-15-32-45-768.csv",
        "px4_log": PX4_DIR + "/log_181_2025-11-21-08-45-50.ulg",
        "pi_log_dir": DAY_DIR + "/DRONE_LOGS/Logs-Detectors-2025-11-19_21-57-02",
        "kind": "long_range",
        "primary_ids": (41, 43),
        "notebook_launch": {"lat_deg": 54.312693, "lon_deg": -2.9847120},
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
# The detectors set for the tags' usual 1.505 s interval. Each flight names its own primary
# detectors ("primary_ids" above); these are the defaults, and the ones the survey flights use.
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

# Putting a flight without a PX4 log on UTC. Two names are written at the start of each session:
# the ground station's pulse log is named after its own clock (local time, which is UTC in
# England in November), and the Pi's log folder after the Pi's clock. Their difference is the
# Pi-to-UTC offset plus a small lag between the two programs starting. build_dataset.py measures
# that lag on the four flights that do have a PX4 log (fitted offset against the names) and uses
# its median for the flight that does not. The names carry 1 ms and 1 s resolution.
PULSE_LOG_NAME = r"Pulse-(\d{4})-(\d\d)-(\d\d)-(\d\d)-(\d\d)-(\d\d)-(\d{3})\.csv$"
PI_DIR_NAME = r"Logs-Detectors-(\d{4})-(\d\d)-(\d\d)_(\d\d)-(\d\d)-(\d\d)$"

# For a flight without a PX4 log, the track and the unconfirmed pulses' positions are
# interpolated from the positions logged with its confirmed pulses (all four detectors). A
# position is given only where a logged one lies within this many seconds.
PULSE_LOG_TRACK_MAX_GAP_S = 2.0
