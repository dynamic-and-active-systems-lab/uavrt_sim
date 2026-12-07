"""Every hand-entered fact the Ponui found-tag dataset is built from, with its source.

Nothing in this file is computed. The build (build_dataset.py, using the shared code in
foundtag.py) reads the raw logs and derives everything else; the facts here came from a notebook,
a spreadsheet, a hub document or a person, so each carries a note saying where.

Paths: the raw logs stay in Michael Shafer's OneDrive. Set UAVRT_FLIGHT_DATA to the folder
FLIGHT_TESTING_DATA if it is mounted somewhere else, and UAVRT_POSTFLIGHT_PY to the folder holding
readpulsetable.py if uavrt_postflight is not at ~/Developer/uavrt/uavrt_postflight.

Times: the ground station's pulse-log names and the PX4 logs' GPS are UTC. New Zealand was on
daylight time (NZDT, UTC+13) until 2025-04-06, so a flight on the morning of 2025-03-20 local has
a UTC date of 2025-03-19. The dates in flight ids are local, as in the notebook and folder names.
"""

import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.dirname(HERE)  # validation/ponui/
DATASET = "ponui"

DATA_ROOT = os.environ.get(
    "UAVRT_FLIGHT_DATA",
    os.path.expanduser(
        "~/Library/CloudStorage/OneDrive-NorthernArizonaUniversity/FLIGHT_TESTING_DATA"),
)
POSTFLIGHT_PY = os.environ.get(
    "UAVRT_POSTFLIGHT_PY", os.path.expanduser("~/Developer/uavrt/uavrt_postflight/python"))

# The pulse-log reader, pinned as for the Cumbria dataset (validation/cumbria/scripts/config.py):
# uavrt_postflight commit 4844f61, python/readpulsetable.py. The build warns on another hash.
READER_COMMIT = "4844f61228ba8f9e7c70c4b2d27e94a7374cfa9b"
READER_SHA256 = "e5cccc5ece26a3fd23f838ec858b7effd670dd7ed15622343e1c3d6bbbfd1173"

DAY5 = "2025-03-20-Ponui-Day5-Thur"
DAY8 = "2025-03-23-Ponui-Day8-Sun"
PX4_DIR = "Flight Controller Logs/2025-03-34-Offload"

# The notebook: FLIGHT_TESTING_DATA/2025-03-NZ-Notebook Record/New Zealand Field Notebook
# Record.pdf, read by eye from the scan. "p9R" means the right-hand page of PDF page 9. The
# notebook writes southern latitudes without the minus sign ("36.887851"); they are negative here.
NOTEBOOK = "2025-03-NZ-Notebook Record/New Zealand Field Notebook Record.pdf"

# Which files belong together. The PX4 logs' file names are not UTC (the controller's clock at
# boot), so they were matched by their GPS time: each log arms 5 to 46 s after the pulse log's
# file-name time. The drone's log folders are named after the Pi's clock, which was wrong and
# reset at each boot; each was matched by its name lying 6 to 79 s before the pulse log's first
# time stamp (the first pulse heard, not the session start). checks.py section 1 confirms each
# pairing by the track fit.
#
# Day 5, 2025-03-20 (notebook p9L and p9R). Four pulse logs that day; the first is left out:
#   Pulse-2025-03-19-20-43-41-207, "Launch @ 36.886489, 175.185863. Flying to find Hakopa. ...
#   RTL because launch site was closer." Left out on Michael's instruction (task brief w2-5).
# The other three follow. Flight 2's maximum was not where the bird was found, and Michael thinks
# the bird moved (task brief), so its tag position is treated as unknown during that flight.
FLIGHTS = [
    {
        "flight_id": "ponui-2025-03-20-flight-2",
        "local_date": "2025-03-20",
        "notebook_ref": "p9L, second entry",
        "notebook_quote": "Second flight @ 36.885781, 175.183456. Flew both sides PKG + Red "
                          "Stony Gully. Got strongest pulses just on west side of ridge (PKG "
                          "side) @ top. Will track manually.",
        "kind": "search",
        "tag": "ch19",
        "tag_position_known": False,
        "tag_position_note": "the bird was searched for on foot for about an hour after this "
                             "flight and not found; Michael thinks it moved before the later "
                             "flights (task brief w2-5). Use for testing an estimator only.",
        "pulse_log": DAY5 + "/HERELINK LOGS/TagTracker Daily/Logs/Pulse-2025-03-19-21-11-08-338.csv",
        "px4_log": PX4_DIR + "/log_90_2025-3-20-10-23-14.ulg",
        "pi_log_dir": DAY5 + "/DRONE LOGS/Logs-Detectors-2025-03-19_03-13-23",
        "primary_ids": (12,),
        "secondary_ids": (13,),
        "notebook_launch": {"lat_deg": -36.885781, "lon_deg": 175.183456},
    },
    {
        "flight_id": "ponui-2025-03-20-flight-3",
        "local_date": "2025-03-20",
        "notebook_ref": "p9R, first two entries",
        "notebook_quote": "Search for ~1 hr. Couldn't locate. Came to other side of gully to "
                          "launch + see drone w/ more refined + slower scan. Launch 36.888374, "
                          "175.185119 / One flight scanning east side PKG. Pulses strongest @ "
                          "bottom in swampy area.",
        "kind": "search",
        "tag": "ch19",
        "tag_position_known": True,
        "pulse_log": DAY5 + "/HERELINK LOGS/TagTracker Daily/Logs/Pulse-2025-03-19-23-13-47-865.csv",
        "px4_log": PX4_DIR + "/log_91_2025-3-20-12-24-04.ulg",
        "pi_log_dir": DAY5 + "/DRONE LOGS/Logs-Detectors-2025-03-19_03-44-48",
        "primary_ids": (12,),
        "secondary_ids": (13,),
        "notebook_launch": {"lat_deg": -36.888374, "lon_deg": 175.185119},
    },
    # PX4 log_92 (file name 12-34-50) lies between log_91 and log_93: 11 s long, armed, never
    # left the ground. log_93 is the flight (armed 23:35:12 UTC). checks.py section 1.
    {
        "flight_id": "ponui-2025-03-20-flight-4",
        "local_date": "2025-03-20",
        "notebook_ref": "p9R, third entry",
        "notebook_quote": "Reset + flew refined mission to map swamp.",
        "kind": "search",
        "tag": "ch19",
        "tag_position_known": True,
        "pulse_log": DAY5 + "/HERELINK LOGS/TagTracker Daily/Logs/Pulse-2025-03-19-23-34-26-893.csv",
        "px4_log": PX4_DIR + "/log_93_2025-3-20-12-44-14.ulg",
        "pi_log_dir": DAY5 + "/DRONE LOGS/Logs-Detectors-2025-03-19_04-05-27",
        "primary_ids": (12,),
        "secondary_ids": (13,),
        "notebook_launch": {"lat_deg": -36.888374, "lon_deg": 175.185119},
    },
    # Day 8, 2025-03-23 (notebook p12R and p13L). Three flights from one launch point.
    {
        "flight_id": "ponui-2025-03-23-flight-1",
        "local_date": "2025-03-23",
        "notebook_ref": "p12R",
        "notebook_quote": "Come to Kauri to get broader scan. Found Mauri @ 160.171 (CH 5 is @ "
                          "160.170). Launch @ 36.888781, 175.179775. Bearing between 345 + 25 "
                          "best guess @ 4. ... Planned big scan. Got pulses but plan was too far "
                          "east. RTL to replan.",
        "kind": "search",
        "tag": "mauri",
        "tag_position_known": True,
        "pulse_log": DAY8 + "/HERELINK_LOGS/TagTracker Daily/Logs/Pulse-2025-03-22-21-22-49-155.csv",
        "px4_log": PX4_DIR + "/log_106_2025-3-23-10-30-48.ulg",
        "pi_log_dir": DAY8 + "/DRONE_LOGS/Logs-Detectors-2025-03-22_04-17-55",
        "primary_ids": (24,),
        "secondary_ids": (25,),
        "notebook_launch": {"lat_deg": -36.888781, "lon_deg": 175.179775},
    },
    {
        "flight_id": "ponui-2025-03-23-flight-2",
        "local_date": "2025-03-23",
        "notebook_ref": "p12R",
        "notebook_quote": "Got good map. Flew 4 batts. Returned after 17:16 + 8:00 min "
                          "(previous flight)",
        "kind": "search",
        "tag": "mauri",
        "tag_position_known": True,
        "pulse_log": DAY8 + "/HERELINK_LOGS/TagTracker Daily/Logs/Pulse-2025-03-22-21-39-27-783.csv",
        "px4_log": PX4_DIR + "/log_107_2025-3-23-10-56-56.ulg",
        "pi_log_dir": DAY8 + "/DRONE_LOGS/Logs-Detectors-2025-03-22_04-34-33",
        "primary_ids": (24,),
        "secondary_ids": (25,),
        "notebook_launch": {"lat_deg": -36.888781, "lon_deg": 175.179775},
    },
    {
        "flight_id": "ponui-2025-03-23-flight-3",
        "local_date": "2025-03-23",
        "notebook_ref": "p13L",
        "notebook_quote": "Planned refined plan, got good map",
        "kind": "search",
        "tag": "mauri",
        "tag_position_known": True,
        "pulse_log": DAY8 + "/HERELINK_LOGS/TagTracker Daily/Logs/Pulse-2025-03-22-22-09-11-170.csv",
        "px4_log": PX4_DIR + "/log_108_2025-3-23-11-23-08.ulg",
        "pi_log_dir": DAY8 + "/DRONE_LOGS/Logs-Detectors-2025-03-22_05-02-04",
        "primary_ids": (24,),
        "secondary_ids": (25,),
        "notebook_launch": {"lat_deg": -36.888781, "lon_deg": 175.179775},
    },
]

NOT_INCLUDED = [
    ("Pulse-2025-03-19-20-43-41-207.csv",
     "day 5's first flight (notebook p9L, 'Flying to find Hakopa ... RTL because launch site was "
     "closer'); left out on Michael's instruction (task brief w2-5). PX4 log_89 and Pi folder "
     "Logs-Detectors-2025-03-19_02-45-55 belong to it."),
]

# The two tags. Each was heard by two detectors on the tag's frequency: one set for 1.333 s (45
# pulses a minute) and one for 2.000 s (30 a minute). The tags actually pulsed every 1.29 s
# (checks.py section 5), inside the 1.333 s detector's +-0.06 s allowance ('tipu'), so that
# detector is the primary one. "CH19" and "Mauri" are the notebook's names.
TAGS = {
    "ch19": {"detectors": {12: 1.333, 13: 2.000}},
    "mauri": {"detectors": {24: 1.333, 25: 2.000}},
}
DETECTOR_TAG = {12: "ch19", 13: "ch19", 24: "mauri", 25: "mauri"}
DETECTOR_INTERPULSE_S = {12: 1.333, 13: 2.000, 24: 1.333, 25: 2.000}

# Found positions, used by checks.py for distances. tags.yaml holds the same, with sources.
FOUND = {
    "ch19": {"lat_deg": -36.887851, "lon_deg": 175.184943},
    "mauri": {"lat_deg": -36.886383, "lon_deg": 175.178570},
}

# noise_dbm_per_hz = 10*log10(noise_psd) + NOISE_CAL_DB. The Airspy Mini bench calibration of
# 2026-11-18, at gain 21 (uavrt hub, tools/analysis/pulse_log_noise.py). Ponui ran gain 20; the
# hub (testing/2026-11-18-bench-mini-vs-hf/README.md, Caveats, and
# testing/2025-03-ponui-usb-ferrites/README.md, result 5) says the Ponui values therefore
# probably read 1 to 2 dB low. Kept as is, so that the column means the same conversion in every
# dataset; the README says so.
NOISE_CAL_DB = -59.81

SAME_PULSE_WINDOW_S = 0.1

PULSE_LOG_NAME = r"Pulse-(\d{4})-(\d\d)-(\d\d)-(\d\d)-(\d\d)-(\d\d)-(\d{3})\.csv$"
PI_DIR_NAME = r"Logs-Detectors-(\d{4})-(\d\d)-(\d\d)_(\d\d)-(\d\d)-(\d\d)$"
PULSE_LOG_TRACK_MAX_GAP_S = 2.0
# Every Ponui flight has a PX4 log, so no session-start lag is needed.
SESSION_LAG_S = None

YAML_TITLE = [
    "# The Ponui found-tag flights in this dataset: kiwi searches on Ponui Island, New Zealand,",
    "# on 2025-03-20 and 2025-03-23 (local dates), each over a tagged bird later found on the",
    "# ground. Written by scripts/build_dataset.py; edit that script or config.py, not this file.",
    "# Paths are relative to FLIGHT_TESTING_DATA in Michael Shafer's OneDrive. Times are UTC.",
]

COMMON_YAML = [
    "# Common to all six flights. Per-flight receiver and detector settings, read from each",
    "# flight's own logs, are under each flight.",
    "common:",
    "  site: Ponui Island, Hauraki Gulf, New Zealand; Red Stony Gully and the Kauri area  "
    "# notebook",
    "  aircraft: NAU VHF drone, CubePilot Cube Orange+ running PX4  # PX4 log header",
    "  gps: CubePilot Here3+ on CAN  # uavrt hub, aircraft/NAU_VHF_DRONE.md; same GPS device id "
    "as the Cumbria flights' PX4 logs",
    "  receiver:",
    "    model: Airspy Mini",
    "    gain: sensitivity preset 20 of 0-21 (the '-h 20' option)  # each flight's controller log",
    "    location: hanging outside the drone's RF shield on a USB extension, plugged into a USB "
    "bulkhead not bonded to the shield  # uavrt hub, testing/2025-03-ponui-usb-ferrites/README.md",
    "    usb_ferrites: two snap-on ferrites on the USB extension (two and three passes), on every "
    "flight after 2025-03-17  # same",
    "    choke: none  # same",
    "    sample_rate_hz: 3000000",
    "    processing: csdr-uavrt fir_decimate_cc 8 to 375 kHz, then airspy_channelize to "
    "3750 Hz channels  # uavrt hub, docs/SOFTWARE_CONTEXT.md section 4",
    "  antenna:",
    "    model: Larsen (Pulse Electronics) PHW150C, end-fed half-wave for 144-174 MHz, "
    "no ground plane  # uavrt hub, aircraft/NAU_VHF_DRONE.md",
    "    whip: untrimmed, at its as-sold length, so resonant near 144 MHz rather than at the "
    "tags' 160 MHz  # same, whip history (Michael, 2026-11-20)",
    "    mounting: hangs below the aircraft on its coax  # same",
    "    cable: RG-316, 15 ft (about 4.6 m)  # uavrt hub, testing/2025-03-ponui-usb-ferrites; "
    "notebook p6R, '15 ft coax + monopole'",
    "    changes_between_flights: none recorded  # notebook, 2025-03-20 and 2025-03-23",
    "    cable_loss_db: not measured",
    "  detector:",
    "    software: \"uavrt_detection; 'ros2enable: false' in the configs; exact build not "
    "recorded\"  # detector_<id>.config",
    "    pulse_width_s: 0.020  # 'tp' in detector_<id>.config; the Cumbria flights used 0.030",
    "  ground_station: TagTracker on a Herelink controller (writes the pulse logs)",
    "  pulse_log_format: \"'# 7' header, 21 fields, the same as the Cumbria logs\"",
    "  pulse_log_reader: uavrt_postflight %s, python/readpulsetable.py" % READER_COMMIT[:7],
    "  noise_calibration_db: %.2f  # noise_dbm_per_hz = 10*log10(noise_psd) + this; a gain-21 "
    "calibration, so probably 1 to 2 dB low at gain 20 (README)" % NOISE_CAL_DB,
    "  utc_offset_local_h: 13  # NZDT; flight ids carry the local date",
]
