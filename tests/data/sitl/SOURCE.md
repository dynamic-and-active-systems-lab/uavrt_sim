# Test data for the SITL injector (task w3-1)

## iq_simulator_2packets.bin

The first two ZeroMQ messages Don Gagne's IQ simulator published, written back to back (each is
the 40-byte header and 4,096 complex float32 samples, 32,808 bytes). `tests/test_sitl_header.py`
checks the injector's header bytes against them.

- **Source:** `simulator/iq_simulator.py` in DonLakeFlyer/MavlinkTagController2 at commit
  `808e270` (branch `external-iq-source`: Don's `main` at `37082ff` plus task w1-6's
  `--simulator external` change, which does not touch the simulator).
- **How recorded, 2026-12-08:** in the Parallels VM (Ubuntu 24.04, aarch64, Python 3.12.3,
  numpy 2.5.3, pyzmq 27.2.0), from the rig's checkout `~/uavrt-rig/repos/MavlinkTagController2`:

  ```
  .venv/bin/python -u simulator/iq_simulator.py --preset strong -P 5599 --seed 7 --duration 1.0 --pri-ppm 0
  ```

  with a ZeroMQ subscriber connected to `tcp://127.0.0.1:5599` that saved the first two messages
  exactly as received (a 10-line pyzmq script, `SUB`, subscribe to everything, `recv()` twice,
  write the bytes). Port 5599 kept it clear of the injector on 5555.
- **What varies:** `timestamp_us` is the VM's monotonic clock and the samples are random (seed 7),
  so only the header layout and the fixed fields are compared, not the values that depend on time.
- **License:** MavlinkTagController2 has no licence file outside `airspyhf_zeromq/` (its
  README.md, "License", at `37082ff`). These are two packets of synthetic noise and tone that
  its simulator generated, not recorded data, kept here only to test the packet format.

## run_a/

The logs of end-to-end run A of task w3-1 (2026-12-08, 05:05 to 05:10 UTC; report
`docs/reports/w3-1-sitl-injector.md`), for `tests/test_sitl_check.py`. Made in the Parallels VM
by `tools/sim/sim_rig.sh start external` (hub branch `w3-1-sitl-injector`), the controller at
`808e270`, the injector at `b846cc3`, and `python -m uavrt_sim.sitl gcs
scenarios/sitl-graythwaite.yaml --mavlink udpout:127.0.0.1:18590` flying the line over tag B.

- `truth.csv`, `detection_events.jsonl`: the injector's, unchanged
  (`~/uavrt-rig/logs/2026-12-09T05-05-49Z/injector/`).
- `detector_2.jsonl`: the Python detector's own log, unchanged
  (`~/uavrt-rig/Logs/Logs-Detectors-2026-12-09_05-07-04/`).
- `gcs_pulses.csv`: every PYTHON_PULSE report the scripted ground station received, unchanged.
- `controller_excerpt.log`: the 5 lines of the rig's `controller.log` that matched
  `START_DETECTION received|Process start: (airspyhf_decimator|iq_simulator|pulse_detector)`
  (the full log, 169 lines, is mostly heartbeats).

Synthetic data from a simulation; no license restrictions.
