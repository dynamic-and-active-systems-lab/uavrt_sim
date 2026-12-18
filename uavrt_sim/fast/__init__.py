"""The fast simulator (docs/INTERFACES.md section 13; DESIGN.md section 5).

It turns a scenario and a drone's path into the pulses the drone would have heard, with no
flight controller, radio or detector, and writes a truth log and a TagTracker pulse log. Task w5-1
built the core: the detection model (detection.py), the chain per pulse (chain.py), the replay
drone (drone.py), the logs (logs.py) and one run (run.py, also `python -m uavrt_sim.fast`). Task
w5-2 adds the kinematic drone, the interface a search algorithm calls and the batch runner.
"""

from .chain import FastChain, PulseRecord  # noqa: F401
from .detection import DetectionError, Report, detector_for  # noqa: F401
from .drone import PoseTable, ReplayDrone, read_pose_table, write_pose_table  # noqa: F401
from .run import RunResult, rerun, run  # noqa: F401
