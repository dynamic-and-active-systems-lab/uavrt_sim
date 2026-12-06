# w1-3-terrain-model: terrain path loss from ITU-R P.1812

**Status:** Done (ITM not wrapped, as the brief allows). **Date:** 2026-12-06.
**Branch:** w1-3-terrain-model. **Commit:** 74e3560 (code and tests; this report follows in the
next commit). **Pull request:** https://github.com/dynamic-and-active-systems-lab/uavrt_sim/pull/4 (draft).

## What was built

`terrain_loss` with `model="p1812"` now returns the basic transmission loss from Py1812, the
Python translation of the ITU's own MATLAB reference code for ITU-R P.1812-8. It reproduces all 63
of the ITU's published validation examples to within 4.4e-8 dB, against a tolerance of 1e-6 dB.
The wrapper only converts units and data structures; no loss is computed outside Py1812.
`model="itm"` raises `NotImplementedError`, because NTIA publishes no Python bindings for ITM.

Files: `uavrt_sim/models/terrain_model.py`, `tests/test_terrain_model.py`,
`tests/data/terrain_model/` (the ITU validation data and `SOURCE.md`), and one line in the
`dependencies` list of `pyproject.toml`.

### The implementation and why I trust it

- **Py1812** (github.com/eeveetza/Py1812, version 8.0, pinned to commit `6c9061d`, 2026-08-28)
  is by Ivica Stevanovic of the Swiss Federal Office of Communications (OFCOM). He also wrote the
  MATLAB reference code that ITU-R Working Party 3M publishes for P.1812. Its docstring says it
  implements P.1812-8, the current edition (09/2025). License: ITU-style permissive (use, modify
  and redistribute with acknowledgment, no warranty). It is not on PyPI, so it installs from
  GitHub.
- **Checked against the ITU's own data, not Py1812's copy.** I downloaded the ITU's
  `P_1812_8.zip` (MATLAB code plus "validation examples for software implementations") from the
  ITU-R Study Group 3 software page and used its 19 profiles and 63 expected losses, which span
  30 MHz to 6 GHz, 1 km to 235 km, both polarizations, sea and land paths, and clutter. Source,
  checksum, date and license are in `tests/data/terrain_model/SOURCE.md`.
- **The test has teeth.** Raising the receiver height by 0.1% pushes 60 of the 63 cases outside
  the tolerance (a one-off script, not a test).

### How the inputs are mapped

- **Units and order.** Distances in meters become kilometers, frequency in hertz becomes
  gigahertz, inside the wrapper. Index 0 (the tag) is P.1812's transmitter.
- **Clutter.** P.1812 needs a representative clutter height for each profile point. The
  profile's `clutter_height_m` is used as given. Where a point has a class but no height, the
  default from P.1812-8 Annex 1 Table 2 applies: open, grass, scrub and water 0 m; suburban 10 m;
  forest and urban 15 m ("Urban/trees/forest"). Table 2 has no row for grass or scrub, so I put
  them with "Open/rural".
- **Refractivity.** P.1812 needs the refractivity lapse rate in the lowest kilometer (dN) and the
  sea-level refractivity (N0) at the path center. The Recommendation takes them from ITU maps that
  may not be redistributed, and the contract has no field for them. The wrapper uses the global
  reference atmosphere of ITU-R P.453-14 equation (11): N0 = 315, which gives dN = 40.1 N-units/km.
  See item 4 below.
- **Radio-climatic zone.** Every point is "inland". A unit test shows that switching to "coastal
  land" with the coast 1 km away changes the loss by less than 1e-9 dB at 50% time.
- **Location percentage.** At 50% (what simulator code always passes) no location variability is
  added. At other values the wrapper computes its spread from P.1812-8 equations (64) and (65);
  a test checks the result.
- **notes** holds the exact inputs passed to Py1812, every intermediate loss Py1812 logs (free
  space, diffraction, troposcatter and so on, keyed by their P.1812 names), the reasons for any
  out-of-range flag, and any warning Py1812 printed. A test checks that calling Py1812 with
  `notes["inputs"]` reproduces the loss exactly.

### Findings the brief asked for

**Tag below 1 m.** Py1812 raises `ValueError` ("The Tx antenna height must be in the range
[1, 3000] m") at both 0.05 m and 0.5 m. It does not clamp and does not return a number (tested).
The ITU's MATLAB reference does the same in `check_limit.m` (I read it; I have no MATLAB or
Octave to run it). NTIA's ITM warns below 1 m and refuses below 0.5 m (read in its
`ValidateInputs.cpp`, not run), so it would not take a 5 cm tag either. The wrapper therefore
raises `ValueError` naming `tx_height_agl_m`. See item 2 for the proposed remedy.

**Paths shorter than 250 m.** Py1812 has no minimum distance. On a clear, flat path from 20 m to
150 m (tag 1 m, drone 100 m) it returns free-space loss over the slant range to within 0.01 dB of
ITU-R P.525-4 equation (4) (tested). At 200 m with the drone at 30 m it adds 0.1 dB of
diffraction (script). It has no ground-reflection term at these ranges, so two-ray remains the
right near model. The wrapper flags these results out of range. Separately, Py1812 refuses
profiles with fewer than 5 points (P.1812-8 itself asks for 3), and the wrapper raises
`ValueError` for them.

**Speed.** I timed this with a script, not a test: the average of 20 calls on an Apple M4 Max,
Python 3.12, numpy 2.5.5, one core. A 100-point profile (3 km at 30 m spacing) takes 0.3 ms per
call. A 1,000-point profile takes 1.1 ms. A 200 by 200 grid (40,000 calls) therefore takes about
12 s with 100-point profiles and 44 s with 1,000-point ones. About a third of each call is the
wrapper's own bookkeeping (the intermediate-loss log and input record).

**P.1812 against ITM.** Not compared, because ITM is not wrapped. NTIA publishes ITM as C++
source with Windows DLLs and a .NET wrapper (github.com/NTIA/itm, release v1.4). A `ctypes`
wrapper would need a compiled library on every machine and in the GitHub checks, which means a
build step outside the files this task owns.

## How it was checked

All by `python -m pytest -m "not network"`: 169 tests pass, 125 of them in
`tests/test_terrain_model.py`. I also ran them on a fresh clone in a clean Python 3.13
environment without the ITU maps, which is what GitHub's checks will see.

- **ITU validation examples** (marked `reference`, 63 cases plus a count check). Each ITU profile
  is converted to a meters `TerrainProfile` and goes through the wrapper's input conversion and
  call. The test checks that the conversion recovers the file's kilometers, heights and clutter,
  then compares the loss with the ITU's value at 1e-6 dB, the tolerance in the ITU's
  `validate_p1812.m`. The examples carry their own refractivity and zones, so the test substitutes
  those after conversion. It also checks that the ITU's two copies of each expected value (profile
  file and results log) agree.
- **Unit conversion.** A meters profile through `terrain_loss` gives the same loss (to 1e-9 dB)
  as Py1812 called directly with the ITU file's kilometers.
- **Validity flag.** Distance at 249, 250, 251 m and at 3,000 and 3,000.1 km. Frequency at 29.9
  and 30 MHz and at 6 and 6.01 GHz. Location percentage at 0.5, 1, 99 and 99.5. Latitude beyond
  80 degrees. Heights at 1, 1.001, 2,999 and 3,000 m pass, and 0.05, 0.5, 0.999 and 3,000.5 m
  raise. Time percentage at 0.5 and 50.5 raises.
- **Sanity.** Over a flat profile, loss rises with distance from 300 m to 20 km, with the drone at
  30 m and at 120 m. A 40 m ridge costs more than 10 dB above free space.
- **Clutter.** Each class gets its Table 2 height. A profile height overrides the default. Forest
  along the path raises the loss by more than 5 dB. Forest only at the two end points changes
  nothing (P.1812-8 equation (1d)).

Not checked by any test: the timings, the refractivity sensitivity in item 4, and the behavior of
the MATLAB reference and of ITM, which I only read.

## For the coordinator

1. **Package added to `pyproject.toml`:** `Py1812 @ git+https://github.com/eeveetza/Py1812@6c9061dd022e93c84169059a016643926ce89964`.
   It installs from GitHub, so the GitHub checks need git, which their Ubuntu runners have.
   Py1812 tries to load the ITU's refractivity map file when imported, and that file cannot be
   shipped. When it is missing, the wrapper imports Py1812 with an empty map set. That is safe
   because the wrapper always passes dN and N0 itself, so the maps are never read. The docstring
   of `_p1812_module` explains this. Please review it, since it is the one place the wrapper
   reaches into the package.
2. **Tag below 1 m (contract section 9, gap 1): proposed remedy.** I recommend evaluating P.1812
   with the tag at 1 m, then adding the two-ray model's height gain between 1 m and the real tag
   height, `L_tworay(h_tag) - L_tworay(1 m)`, at the same drone position and with the same ground
   constants. This keeps the far model untouched and moves the low-height physics into the module
   that already models the ground at the tag. Precedent: ITU-R P.1546-6 Annex 5 section 9 corrects
   its predictions for receiving antenna height the same way (a model at a reference height plus a
   height-gain term), though only down to 1 m. Case against: a pure two-ray height gain keeps
   falling as the antenna approaches the ground, where in reality the surface wave holds the field
   up below a "minimum effective antenna height" that is of order a meter at VHF over land
   (Bullington, "Radio Propagation Fundamentals", Bell System Technical Journal 36, 1957; from
   memory, not checked here). So the correction may overstate the loss of a 5 cm tag; DESIGN.md
   section 13, item 4 already lists the surface wave as a known limitation. Until you decide, the
   wrapper raises `ValueError` for heights below 1 m. That departs from contract section 4
   ("evaluate anyway and flag") because the reference refuses the input, and the wrapper does not
   alter the reference.
3. **Other inputs the reference refuses:** a time percentage outside 1 to 50, and a profile with
   fewer than 5 points. Both raise `ValueError` naming the argument. At 30 m spacing, paths
   shorter than about 120 m have fewer than 5 points. The blend already allows the far loss to be
   NaN where its weight is 0, so the link module can skip the terrain model below the blend's
   start. If it does call it there, it needs a finer `spacing_m`.
4. **Refractivity has no home in the contract.** I propose two site keys, the median dN and N0
   from the ITU maps at the site, looked up once by whoever adds a site. I looked them up from the
   maps (bilinear interpolation, as Py1812 does): Ponui dN 43.3, N0 333.7; Cumbria dN 40.4, N0
   323.0; Flagstaff dN 29.7, N0 314.4. The wrapper's fixed values are dN 40.1, N0 315. Over 200
   random hilly paths of 0.3 to 5 km at 150 MHz (a script, not a test), using the Ponui values
   changed the loss by at most 2.0 dB, Cumbria 0.8 dB and Flagstaff 0.06 dB. Nearly all of that
   comes from N0, which P.1812 uses only in its troposcatter term. That term comes within a few dB
   of the diffraction term only on deeply shadowed paths (diffraction loss over about 35 dB), so
   typical paths change by much less. If you add the keys, `terrain_loss` needs a way to receive
   them, which means a signature change.
5. **Clutter right at the tag does not reach P.1812.** Its equation (1d) adds clutter only at
   intermediate profile points, so the per-tag "under a tree" override in DESIGN.md section 8 has
   no effect on the far model (tested). If that override should matter, it needs a separate
   terminal clutter loss, for example ITU-R P.2108 section 3.1, for which NTIA publishes a Python
   package (`NTIA/p2108-python`). I have not evaluated it.
6. **Surface elevation data (gap 4).** P.1812-8 section 3.2.2 describes using a surface model
   directly, with no clutter heights added. Its terminal heights are still meant to be bare
   ground, which a surface model like Copernicus GLO-30 cannot give in forest. The wrapper uses the
   profile's heights and clutter as given. A profile built from a surface model should therefore
   carry clutter height 0, or clutter is counted twice. The wrapper cannot tell which kind of data
   it has (`elevation_source` names the source but not its type), so the terrain or link module
   has to decide.
7. **Location percentages other than 50** use a prediction resolution of 100 m in P.1812-8
   equation (64) (the area behind its Table 6), set as a module constant. Simulator code never
   uses this path.
8. **Two helpers beyond the contract.** `p1812_inputs` (the conversion) and `run_p1812` (the call)
   are public so that the reference tests can substitute each ITU example's own refractivity and
   zones. Other modules should keep calling `terrain_loss` only.
9. **P.1812's scope** says it "is not suitable for propagation predictions on either air-ground or
   space-Earth radio circuits", but it also covers terminals up to about 3 km above ground. I read
   the first as aimed at aircraft paths (ITU-R P.528's domain), and a drone 30 to 120 m up as
   within the second. A reviewer may ask about it, so I mention it here.

## For Michael

1. Claude Code's auto mode blocked installing Py1812 from GitHub into this task's own environment
   until you approved it. Other tasks that need a package from GitHub will stop at the same point.
   A permission rule allowing `pip install` inside `~/Developer/uavrt_sim_worktrees/*/.venv` would
   avoid that.
