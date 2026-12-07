"""Every hand-entered fact the Cumbria dropped-tag dataset is built from, with its source.

Nothing in this file is computed. The build (build_dataset.py, using the shared code in
validation/ponui/scripts/foundtag.py) reads the raw logs and derives everything else.

Paths: the raw logs stay in Michael Shafer's OneDrive. Set UAVRT_FLIGHT_DATA to the folder
FLIGHT_TESTING_DATA if it is mounted somewhere else, and UAVRT_POSTFLIGHT_PY to the folder holding
readpulsetable.py if uavrt_postflight is not at ~/Developer/uavrt/uavrt_postflight.
"""

import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.dirname(HERE)  # validation/cumbria-dropped-tag/
DATASET = "cumbria-dropped-tag"

DATA_ROOT = os.environ.get(
    "UAVRT_FLIGHT_DATA",
    os.path.expanduser(
        "~/Library/CloudStorage/OneDrive-NorthernArizonaUniversity/FLIGHT_TESTING_DATA"),
)
POSTFLIGHT_PY = os.environ.get(
    "UAVRT_POSTFLIGHT_PY", os.path.expanduser("~/Developer/uavrt/uavrt_postflight/python"))

# The pulse-log reader, pinned as for the Cumbria dataset: uavrt_postflight commit 4844f61.
READER_COMMIT = "4844f61228ba8f9e7c70c4b2d27e94a7374cfa9b"
READER_SHA256 = "e5cccc5ece26a3fd23f838ec858b7effd670dd7ed15622343e1c3d6bbbfd1173"

DAY_DIR = "2025-11-20-Cumbria-Day4-Thur"

# The notebook: FLIGHT_TESTING_DATA/2025-11-25-Cumbria-Processing/Scan from 2025-11-25 08_42_21
# AM.pdf (the one validation/cumbria/README.md names), read by eye. "p7R" is the right-hand page
# of PDF page 7. Local time in England in November is UTC.
#
# The flight is the day's first, "1)", in the entry for 2025-11-20 (p7R):
#   "2025-11-20 / Tracking Hazel's shed collar / Launch @ 54.274550, -2.965251 / Hazel Bearing
#   @ 60 / Can't pick up Henry / 1) Planned Scan for Hazel. Will also listen to Doris. / 11:06am
#   / Found tag @ 54.274651 -2.963797 / found after rate change when ..." (the line after "when"
#   is too faint to read; it may begin "Mic").
# Its files: the ground station's pulse log and the drone's log folder both carry the prefix
# "01-" that Michael added, and the folder's name (the Pi's clock at the session start,
# 2025-11-19 16:29:29) is 35 s before the pulse log's first time stamp.
# NO PX4 LOG: the archive (2026-11-29-PX4_LOG_ARCHIVE) starts at log_177 on 2025-11-21, and no
# .ulg or .tlog of 2025-11-20 exists anywhere in FLIGHT_TESTING_DATA. So the clock comes from the
# session start (SESSION_LAG_S below), the track from the positions logged with the pulses, and
# there is no take-off height above sea level: drone_amsl_m is empty.
FLIGHTS = [
    {
        "flight_id": "cumbria-2025-11-20-dropped-collar",
        "local_date": "2025-11-20",
        "notebook_ref": "p7R, entry for 2025-11-20, flight 1",
        "notebook_quote": "Tracking Hazel's shed collar. Launch @ 54.274550, -2.965251. Hazel "
                          "Bearing @ 60. Can't pick up Henry. 1) Planned Scan for Hazel. Will "
                          "also listen to Doris. 11:06am. Found tag @ 54.274651 -2.963797. "
                          "found after rate change when [illegible]",
        "kind": "search",
        "tag": "hazel",
        "tag_position_known": True,
        "pulse_log": DAY_DIR + "/HERELINK_LOGS/01-Pulse-2025-11-20-11-19-23-114.csv",
        "px4_log": None,
        "pi_log_dir": DAY_DIR + "/DRONE_LOGS/01-Logs-Detectors-2025-11-19_16-29-29",
        # Detector 15, set for 1.000 s, heard the collar's train: it pulsed every 1.003 s, the
        # tags' mortality rate (below), all flight. Detector 14, set for the normal 1.505 s,
        # heard 10 pulses (checks.py section 5).
        "primary_ids": (15,),
        "secondary_ids": (14,),
        "notebook_launch": {"lat_deg": 54.274550, "lon_deg": -2.965251},
    },
]

# Doris (detectors 16 and 17, 173.567 MHz) was listened for on the same flight; she was not found
# that day and her position is unknown, so her 7 confirmed pulses and her detector logs are left
# out. The other flights of 2025-11-20 searched for Doris and Henry, whose positions are unknown.
NOT_INCLUDED = [
    ("04-, 06- and 07-Pulse-2025-11-20-*.csv",
     "the day's later flights, for Doris, who was not found that day (notebook p8L and p8R)"),
    ("03-Pulse-2025-11-20-12-43-40-442.csv", "empty file (0 bytes)"),
]

# Hazel's collar. Name and frequency: MapLog.xlsx (2025-11-25-Cumbria-Processing/MAPPING/),
# sheet NameFreqs, "Hazel 173.398"; TagNames.xlsx calls the same frequency "Foxtrot". Pulse
# rates: notebook p3R, 2025-11-17, "Realized I converted interpulse wrong. Should be 1505 ms/pulse
# normal and 1000 ms/pulse"; p3L, earlier the same day, names the second rate "Mortality". That is
# why each tag that week had one detector set for 1.505 s and one for 1.000 s.
TAGS = {"hazel": {"detectors": {14: 1.505, 15: 1.000}}}
DETECTOR_TAG = {14: "hazel", 15: "hazel"}
DETECTOR_INTERPULSE_S = {14: 1.505, 15: 1.000}

FOUND = {"hazel": {"lat_deg": 54.274651, "lon_deg": -2.963797}}

# The other records of the same collar's position, for comparison (checks.py section 11).
OTHER_POSITIONS = [
    ("MapLog.xlsx, sheet Record, 2025-11-20 order 3, 'Hazel Position'",
     54.274651, -2.963847),
    ("notebook p7R, 2025-11-19 'For tomorrow': 'Hazel's dropped collar 54.27464, -2.9636'",
     54.27464, -2.9636),
]

# The same conversion as the Cumbria dataset: Airspy Mini at gain 21, as flown here.
NOISE_CAL_DB = -59.81

SAME_PULSE_WINDOW_S = 0.1

# The pulse log and folder names carry Michael's "01-" prefix; the patterns allow it.
PULSE_LOG_NAME = r"Pulse-(\d{4})-(\d\d)-(\d\d)-(\d\d)-(\d\d)-(\d\d)-(\d{3})\.csv$"
PI_DIR_NAME = r"Logs-Detectors-(\d{4})-(\d\d)-(\d\d)_(\d\d)-(\d\d)-(\d\d)$"
PULSE_LOG_TRACK_MAX_GAP_S = 2.0

# Putting a flight without a PX4 log on UTC: Pi-to-UTC offset = (pulse-log name, UTC) - (Pi
# folder name, Pi clock) - lag. The lag is the median of the four lags measured on the
# 2025-11-21 Cumbria flights that have PX4 logs, the next day with the same software:
# 0.65, 0.68, 1.78 and 1.14 s (validation/cumbria/checks_output.txt, section 9). The Ponui
# flights of March 2025, with older software, show 4 to 7 s (validation/ponui/checks_output.txt),
# so the lag depends on the software and only the November values apply here.
SESSION_LAG_S = 0.91

YAML_TITLE = [
    "# The Cumbria dropped-tag flight: a search on 2025-11-20 for a pine marten's collar that had",
    "# fallen off (Hazel's), found on the ground afterwards. Written by scripts/build_dataset.py;",
    "# edit that script or config.py, not this file. Paths are relative to FLIGHT_TESTING_DATA in",
    "# Michael Shafer's OneDrive. Times are UTC (also local time in England in November).",
]

COMMON_YAML = [
    "common:",
    "  site: south of Graythwaite, west of Windermere, Cumbria, England, about 5.9 km south of "
    "the 2025-11-21 test tags  # notebook launch point",
    "  aircraft: NAU VHF drone, CubePilot Cube Orange+ running PX4  # the same aircraft as "
    "validation/cumbria; no PX4 log of this flight",
    "  gps: CubePilot Here3+ on CAN  # uavrt hub, aircraft/NAU_VHF_DRONE.md",
    "  receiver:",
    "    model: Airspy Mini",
    "    gain: sensitivity preset 21 of 0-21 (the '-h 21' option; the maximum)  # controller log",
    "    location: inside the drone's RF shield, plugged into the Raspberry Pi  "
    "# uavrt hub, testing/2025-11-24-cumbria-mini-choke/README.md",
    "    choke: common-mode choke at the receiver's SMA connector, fitted on every flight "
    "from 2025-11-18 to 2025-11-24  # same",
    "    sample_rate_hz: 3000000",
    "    processing: csdr-uavrt fir_decimate_cc 8 to 375 kHz, then airspy_channelize to "
    "3750 Hz channels  # uavrt hub, docs/SOFTWARE_CONTEXT.md section 4",
    "  antenna:",
    "    model: Larsen (Pulse Electronics) PHW150C, end-fed half-wave for 144-174 MHz, "
    "no ground plane  # uavrt hub, aircraft/NAU_VHF_DRONE.md",
    "    whip: trimmed with a NanoVNA to about 173 MHz for Cumbria; exact frequency and "
    "length not recorded  # same",
    "    mounting: hangs below the aircraft on its coax  # same",
    "    cable: RG-316, 15 ft (about 4.6 m)  # uavrt hub, testing/2025-11-24-cumbria-mini-"
    "choke/README.md",
    "    changes_from_the_2025-11-21_flights: none recorded  # notebook, 2025-11-20 and 21",
    "  detector:",
    "    software: \"uavrt_detection; 'ros2enable: false' in the configs; exact build not "
    "recorded\"  # detector_<id>.config",
    "  ground_station: TagTracker on a Herelink controller (writes the pulse logs)",
    "  pulse_log_format: \"'# 7' header, 21 fields, the same as the 2025-11-21 logs\"",
    "  pulse_log_reader: uavrt_postflight %s, python/readpulsetable.py" % READER_COMMIT[:7],
    "  noise_calibration_db: %.2f  # noise_dbm_per_hz = 10*log10(noise_psd) + this; "
    "uavrt hub tools/analysis/pulse_log_noise.py" % NOISE_CAL_DB,
]
