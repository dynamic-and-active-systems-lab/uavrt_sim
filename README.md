# uavrt_sim

Radio propagation simulator for UAV-RT wildlife radio telemetry. It predicts the signal a drone
would receive from tagged animals on a real site, for signal-strength maps, for developing search
algorithms, and for testing the flight software with realistic input.

The propagation model it is built on is a separate package, rf_prop
(github.com/dynamic-and-active-systems-lab/rf_prop, private for now): installing uavrt_sim needs
read access to it. Start with `DESIGN.md`. The rules that let several people or agents build it at
once are in `docs/INTERFACES.md`, and the current plan is `docs/PLAN.md`.

How work is organized, and how to set up a checkout, is in `CLAUDE.md`.

Licence: GPL-3.0-or-later, matching the other UAV-RT components.
