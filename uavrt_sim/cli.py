"""The `uavrt-sim` command. Owned by the coordinator.

Since the split (2026-12-15) the commands are rf_prop's (`rf-prop`), run with UAV-RT's scenario
loader, so they read UAV-RT scenario files (tags, pulses, height_below_drone_m) as before.
`uavrt-sim fast` is the fast simulator (`python -m uavrt_sim.fast`, task w5-1). The SITL injector
has its own entry point, `python -m uavrt_sim.sitl`.
"""

from __future__ import annotations

import sys

from rf_prop import cli as _rf_cli
from rf_prop.maps import cli as _maps_cli

from .models.scenario import load_scenario

PROG = "uavrt-sim"
COMMANDS = dict(_rf_cli.COMMANDS)
COMMANDS["fast"] = ("uavrt_sim.fast.__main__", None, "run the fast simulator along a pose table (INTERFACES section 13)")


def _maps(argv: list[str], prog: str) -> int:
    return int(_maps_cli.main(argv, prog=prog, scenario_loader=load_scenario) or 0)


def _fast(argv: list[str], prog: str) -> int:
    from .fast.__main__ import main as fast_main

    return int(fast_main(argv[1:], prog=f"{prog} fast") or 0)


# The commands that read scenario files use UAV-RT's loader; view and figures read only signal files.
_OWN = {name: _maps for name in ("prefetch", "volume", "section", "export")}
_OWN["fast"] = _fast


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    code = _rf_cli.main(argv, prog=PROG, commands=_OWN)
    if not argv or argv[0] in ("-h", "--help") or argv[0] not in COMMANDS:
        print(f"  {'fast':10s} {COMMANDS['fast'][2]}")  # rf_prop's list has only its own commands
    return code


if __name__ == "__main__":
    sys.exit(main())
