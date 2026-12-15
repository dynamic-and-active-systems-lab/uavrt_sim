"""UAV-RT's own model code: the tag scenario format and the tags' signals.

The propagation physics (terrain, two-ray, ITU-R P.1812, antennas, the link) lives in rf_prop
since 2026-12-15; import it from there (rf_prop.link, rf_prop.geometry and so on). Ownership
of each module is listed in docs/INTERFACES.md.
"""
