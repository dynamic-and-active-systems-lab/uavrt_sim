# The SITL injector

Feeds MavlinkTagController2 the receiver samples (IQ) a drone would get from a scenario's tag,
worked out from uavrt_sim's link model and the drone's pose in PX4 SITL, so Don Gagne's
decimator, detector and controller, and TagTracker, run unchanged on top. It replaces Don's
`iq_simulator.py` when the controller runs with `--simulator external` (task w1-6). Built in task
w3-1; `docs/reports/w3-1-sitl-injector.md` has the results.

```mermaid
flowchart TB
  PX4["PX4 SITL"] -->|"MAVLink, UDP 14590 to 14591<br/>position, attitude, tunnel commands"| M["live.MavlinkInput"]
  M -->|pose| I["injector.Injector"]
  M -->|"start, stop, uploaded tags<br/>(tunnel.DetectionWatcher)"| I
  SC[("scenario file")] --> I
  I -->|"Link.received_power per pulse"| L["models/link.py"]
  I -->|"pulses, noise<br/>(models/tag_signal.py)"| P["hfplus: 40-byte header, float32 IQ"]
  P -->|"ZeroMQ PUB tcp 5555, 768,000 samples/s,<br/>paced by the wall clock"| D["airspyhf_decimator"]
  I --> T[("truth.csv,<br/>detection_events.jsonl")]
```

## Running it

The hub's rig does everything: `tools/sim/sim_rig.sh start external [scenario]` starts PX4 with
its home at the scenario's take-off point, the injector's own MAVLink stream, the injector and
the controller (see `tools/sim/sim_rig_vm.sh`). By hand, in the VM:

```
python -m uavrt_sim.sitl run scenarios/sitl-graythwaite.yaml        # live
python -m uavrt_sim.sitl gcs scenarios/sitl-graythwaite.yaml --mavlink udpout:127.0.0.1:18590 --out DIR
python -m uavrt_sim.sitl check RUN_DIR --controller-log ... --detector-dir ... --gcs-pulses DIR/gcs_pulses.csv
python -m uavrt_sim.sitl offline SCENARIO --pose-track track.csv --iq-out iq.bin --out DIR
python -m uavrt_sim.sitl home SCENARIO                                # PX4 home: lat lon amsl
```

`gcs` is a scripted ground station: it uploads the scenario's tag (or a deliberately wrong one,
`--upload-offset-hz`), flies a straight line over it at 60 m above take-off, starts and stops
detection and saves every pulse report. `check` compares a run's logs with its truth log (module
docstring of `check.py`). `offline` reads poses from a CSV file and writes the packets, back to
back, to a file; the same seed and track give the same bytes.

## Files a run writes

In the run folder (default `data_dir()/runs/<scenario>/<UTC time>-sitl/`; the rig uses
`~/uavrt-rig/logs/<start time>/injector/`): `truth.csv` and `detection_events.jsonl` in the
formats of `docs/INTERFACES.md` section 7, copies of the scenario and site files, and
`injector.log`. The truth log's comment lines add the IQ scale and how the two clocks were
written. In the detection events, `uploaded_tags` is a list of the tags as the operator uploaded
them: `id`, `frequency_hz`, `pulse_width_s`, `interval1_s`, `interval2_s`,
`interval_uncertainty_s`, `interval_jitter_s`, `k`, `false_alarm_probability`, `channel_number`,
`channel_center_frequency_hz`, `name` (TunnelProtocol.h's TagInfo_t in seconds and hertz). It is
empty for the start assumed from the scenario.

## How the injector hears the operator's start of detection

TagTracker sends the tag upload and start and stop of detection to the controller as MAVLink
TUNNEL messages addressed to system 1, component 191, through PX4. PX4 forwards a message
addressed to a component only to links on which it has already seen that component
(`Mavlink::forward_message` in PX4-Autopilot's `src/modules/mavlink/mavlink_main.cpp`, which
asks `MavlinkReceiver::component_was_seen`). Tested in the VM on 2026-12-08 with PX4 at
`cd68f944d4`: listening as component 192 the injector's stream carried no TUNNEL message at
all; listening as 191 it carried every one (START_TAGS, TAG, END_TAGS, START_DETECTION,
STOP_DETECTION, SET_LOG_LEVEL) and the controller still received and acknowledged them all. No
PX4 parameter changes this; `MAV_x_FORWARD` only switches forwarding on.

So the injector listens as component 191 and sends nothing but replies to PX4's own PING
requests, addressed to PX4 (system 1, component 1). PX4 keeps those and does not forward them,
and they are what make PX4 count component 191 as present on the injector's link. A different
`--component-id` makes the injector use the scenario's tuning throughout. The controller's
acknowledgments go to the ground station, not here, so a start the controller refused still
counts as a start; the check after each run catches that.

## Limits

One tag (the controller's HF+ and simulator path serves one). No shadowing or fading yet (phase
3), no receiver spur or frequency error, no antenna swing. A tag more than 1.7 kHz from the
tuned frequency is refused at start-up if the scenario's own tuning puts it there, and only
warned about if the operator's tuning does (the experiment the operator's belief allows).
