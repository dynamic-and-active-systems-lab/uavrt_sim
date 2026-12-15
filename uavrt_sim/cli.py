"""The `uavrt-sim` command. Owned by the coordinator.

Since the split (2026-12-15) the commands are rf_prop's (`rf-prop`), run with UAV-RT's scenario
loader, so they read UAV-RT scenario files (tags, pulses, height_below_drone_m) as before. The
SITL injector has its own entry point, `python -m uavrt_sim.sitl`.
"""

from __future__ import annotations

import sys

from rf_prop import cli as _rf_cli
from rf_prop.maps import cli as _maps_cli

from .models.scenario import load_scenario

PROG = "uavrt-sim"
COMMANDS = dict(_rf_cli.COMMANDS)


def _maps(argv: list[str], prog: str) -> int:
    return int(_maps_cli.main(argv, prog=prog, scenario_loader=load_scenario) or 0)


# The commands that read scenario files use UAV-RT's loader; view and figures read only signal files.
_OWN = {name: _maps for name in ("prefetch", "volume", "section", "export")}


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    return _rf_cli.main(argv, prog=PROG, commands=_OWN)


if __name__ == "__main__":
    sys.exit(main())
