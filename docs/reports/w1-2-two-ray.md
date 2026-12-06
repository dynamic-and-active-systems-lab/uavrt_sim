# w1-2-two-ray: two-ray model

**Status:** Done. **Date:** 2026-12-06. **Branch:** w1-2-two-ray.
**Commit:** 13bfa3f (code and tests; this report is the commit after it). **Pull request:** https://github.com/dynamic-and-active-systems-lab/uavrt_sim/pull/3 (draft).

## What was built

The two-ray model (direct ray plus one ray reflected off flat ground) is implemented to the
contract's signatures, with ground constants from the equations of ITU-R P.527-6 (09/2021), the
edition in force. All 92 of its tests pass offline, and one million evaluations take 0.05 s.
The finding that matters most is in "For the coordinator", item 1: a tag a few centimeters up
produces no peaks or nulls at any drone height the simulator will fly.

Files: `uavrt_sim/models/tworay.py`, `tests/test_tworay.py`, and in `tests/data/tworay/` a
`SOURCE.md` and the values read off the P.527-6 figures.

- **Ground constants** (the function that returns permittivity and conductivity for a named
  ground type) use P.527-6's water model (its equations 5 to 27) and soil model (equations 57
  to 70). P.527-6 no longer defines "wet ground", "medium dry ground" and so on. Those names
  survive only as a graph of the older P.527-3 curves (P.527-6 Figure 24). How each name maps
  onto the equations is in item 2 below and in a comment in the module.
- **Reflection coefficient** follows P.527-6 equations 91 (vertical) and 92 (horizontal), with
  the complex permittivity eps' - j sigma / (2 pi f eps_0) of its equation 1b. Sign convention:
  fields vary as exp(+j 2 pi f t). Both polarizations are exactly -1 at grazing incidence. At
  normal incidence the vertical coefficient is minus the horizontal one (P.527-6 equation 96).
  Over a perfect conductor the vertical coefficient is +1, which is what image theory gives for
  a vertical dipole, so the scalar sum of the two rays is right in that limit.
- **Two-ray loss** is the free-space loss over the direct ray (ITU-R P.528-5 equation 25) minus
  20 log10 of the phasor sum of the two rays. That sum is P.528-5 equations 61 to 66 on a flat
  earth (divergence factor 1, ray-length factor r1/r2) without P.528-5's cap at 0 dB. Each ray
  is weighted by the antenna amplitude gains in its own direction, with the elevation-angle
  signs of the contract (docs/INTERFACES.md section 5). The path difference is computed as
  4 h_t h_r / (r1 + r2) rather than r2 - r1, which would lose all precision at long range.

## How it was checked

Every item below is a test in `tests/test_tworay.py` unless it says otherwise.

**Against published figures and formulas** (marked `reference`):

- P.527-6 Figures 2, 14 and 16 (complex permittivity of water and of silty loam soil, 0.1 to
  100 GHz), 19 points read by eye. All agree within the reading allowance, for example wet soil
  at 0.1 GHz: 29.42 - j7.84 computed, about 29.4 - j7.8 read.
- P.527-6 Figures 21 and 22 (emissivity, 1 - |r|^2, of sea water and silty clay soil at normal
  incidence), 8 points. This checks the ground model and the Fresnel equations together. Seven
  agree within 0.005. Sea water at 100 GHz is 0.568 computed against about 0.59 read; I could
  not find why, and it is far from 150 MHz.
- P.528-5 section 9, which computes the same reflection coefficient by a different algebraic
  route: agreement within 1e-6 in magnitude across 3 grounds, 3 frequencies, 10 angles and both
  polarizations. The phase has the opposite sign there (P.528-5 uses exp(-j 2 pi f t)).
  P.528-5 equation 75 appears to be misprinted (`tests/data/tworay/SOURCE.md`).

The figure readings check the soil equations only at 0.1 GHz and above. Nothing published at
150 MHz itself was compared.

The PDF's text layer drops superscripts, so the soil equations could be read two ways (water
content multiplied by, or raised to, the exponents beta' and beta''). Only the reading as
exponents reproduces Figures 14 and 16. The other misses by 20 to 100 percent (checked once by
hand, not kept as a test).

**Against closed forms:**

- Plane-earth law: over a near-perfect conductor, horizontal polarization, heights 2 m and 10 m,
  10 to 100 km, the loss is within 0.01 dB of 20 log10(d^2 / (h_t h_r)), slope 40.00 dB per
  decade. Over real ground the slope is still 40 dB per decade, and the offset matches the
  small-angle formula for 1 + Gamma within 0.02 dB.
- Heights much larger than the distance: the field relative to free space stays between
  1 - |Gamma| r1/r2 and 1 + |Gamma| r1/r2, reaches both, and its power averages to
  1 + |Gamma|^2 (r1/r2)^2 within 3 percent over 30 interference cycles.
- Peaks and nulls with height: tag at 10 m, 2 km away, receiver climbing to 650 m. Over the
  conductor, the first three nulls fall within 0.02 m of the heights where r2 - r1 = n lambda,
  and the peaks within 0.2 percent of (n + 1/2) lambda. Over real ground with horizontal
  polarization, all extremes fall within 1 percent of the phase condition including the phase
  of Gamma. Vertical polarization over real ground was not tested this way: near the Brewster
  angle |Gamma| changes fast enough to move the extremes up to 7 percent off that condition.
- Reflection coefficient: tends to -1 at grazing, monotonically, for every ground type and
  both polarizations. Over lossless ground the vertical coefficient is exactly 0 at the
  Brewster angle. Over lossy ground it has a single minimum within 1.5 degrees of
  arctan(1/sqrt|eps|), below 0.6 times the horizontal coefficient there. A near-perfect
  conductor gives |Gamma| = 1 within 1e-4. |Gamma| never exceeds 1.

**Gains:** a tag gain that is zero for downward directions leaves exactly the free-space loss.
The same gain at a drone above the tag removes both rays and gives infinite loss, because both
rays reach the drone from below. A receiver below the transmitter loses only the reflected ray.
A recording gain function confirms the four elevation angles match the contract.

**Speed:** one million evaluations take 0.046 to 0.054 s with isotropic antennas and 0.074 to
0.076 s with gain functions on both ends (Apple M4 Max, five runs each, measured outside the
test suite). The test requires under 1 s.

**Not checked:** no textbook two-ray worked example. I could not get a copy of one to check
against, and did not want to rely on a number remembered from a book.

## For the coordinator

1. **A tag a few centimeters up gives no peaks or nulls at the heights the drone flies.** The
   first null in drone height falls where r2 - r1 = lambda, at about h_r = lambda d / (2 h_t).
   At 150 MHz, a 5 cm tag and 100 m range, that is 2000 m. Below 30 cm the tag's height barely
   matters: at 100 m range with the drone at 30 m, vertical polarization over medium dry
   ground, the loss is 55.71 dB with the tag on the ground and 55.98 dB at 30 cm. The signal is
   set by 1 + Gamma at the grazing angle, so it rises smoothly as the drone climbs or comes
   closer. For a 5 cm tag, vertical polarization, the loss relative to free space runs from
   +12.5 dB (300 m out, drone at 10 m) to -3.8 dB (50 m out, drone at 120 m). The brief and
   DESIGN.md section 8 expect peaks and nulls that the estimator can use. Those appear only
   for tags a meter or more off the ground. (Numbers computed with the module, not kept as
   tests.)
2. **Ground-type mapping, needs your decision.** wet_ground uses water content 0.5 and
   very_dry_ground 0.07; P.527-6 section 3 itself uses those two values for "wet soil" and
   "dry soil". medium_dry_ground uses 0.3, my choice: it gives a permittivity of 14.9, matching
   the 15 that the old curves give "medium dry ground". All three soils are P.527-6's silty
   loam at 23 deg C, and the waters are at 20 deg C, the conditions of P.527-6's own figures.
   fresh_water is P.527-6's pure water, which lacks dissolved salts. At 150 MHz:

   | Name | Permittivity | Conductivity, S/m | Old curve (P.527-6 Fig. 24) |
   |---|---|---|---|
   | sea_water | 71.7 | 4.80 | 70, about 5 |
   | fresh_water | 80.1 | 0.0055 | 80, a few times 1e-3 |
   | wet_ground | 29.4 | 0.046 | 30, about 2e-2 |
   | medium_dry_ground | 14.9 | 0.031 | 15, about 3e-3 |
   | very_dry_ground | 3.78 | 0.010 | 3, 1e-4 |

   The soil model is about ten times lossier than the old curves at VHF and cannot reproduce
   "very dry ground" at all: below a water content of about 0.05 it has no real solution at
   150 MHz. The reflection coefficients differ less than the conductivities suggest. I compared
   very_dry_ground with the old very-dry values at 2, 10, 30 and 60 degrees grazing, both
   polarizations. |Gamma| differs by at most 0.04 at 2 and 10 degrees. The largest difference is
   0.08 against 0.001 in vertical polarization at 30 degrees, near the Brewster angle. If you want the old classes reproduced exactly, the options are a table of
   the old values (read off a graph, which the brief ruled out) or renaming the soil classes
   by water content.
3. **Polarization matters more than ground type.** Horizontal polarization is 7 to 33 dB below
   free space in the geometries above; vertical stays within -4 to +13 dB of it. The contract
   does not say where the polarization passed to the two-ray model comes from. A collar tag's
   whip may trail along the ground (horizontal) rather than stand up, and the drone's hanging
   monopole is vertical, so the real case may be mixed. The link module (wave 2) needs a rule,
   probably a scenario setting per tag.
4. **Surface wave (not implemented).** Norton's formulation adds a third term to the two rays:
   roughly (1 - Gamma) times the reflected-ray field times an attenuation function of distance
   and ground constants. It matters where 1 + Gamma is small, that is at low grazing angles
   with a tag near the ground: exactly the far, low part of a survey. I did not estimate its
   size. A tag at height zero gives a finite loss in this module, set by 1 + Gamma, and that
   is the regime where the missing term is largest. Before trusting low-angle results, compare
   against a surface-wave calculation at a few points, for example from ITU-R P.368's
   method or Bullington's 1957 summary.
5. **Roughness and vegetation (not implemented).** The reflection point sits right beside the
   tag: d h_t / (h_t + h_r) from it, 17 cm at 100 m range with the drone at 30 m (image
   geometry). So the burrow, litter and plants around the tag set Gamma, not open ground. The
   usual smoothness test (Rayleigh criterion: height variation below lambda / (8 sin psi))
   allows 0.5 m at 30 degrees grazing and 0.29 m at 60 degrees at 150 MHz. Tussocks, roots
   and burrow edges are that size, so at steep angles the specular reflection will be
   weakened. A roughness factor such as Ament's exp(-2 (k sigma_h sin psi)^2) on |Gamma|, with
   sigma_h a scenario parameter, is the common fix; I have not checked it against a source.
   P.527-6 equation 4 gives penetration depths at 150 MHz of 0.6 m in wet and medium soil and
   1.0 m in dry soil. Layers in the top meter (P.527-6 section 2.1) therefore change Gamma too.
6. **The tag's own antenna is in the ground's near field.** At 5 cm the tag is lambda/40 above
   the ground, and its impedance and pattern are not those in free space. The two-ray model
   cannot represent that. The per-tag offset in the Cumbria validation (DESIGN.md section 13)
   will absorb it, and it should be described as absorbed rather than modeled.
7. **The two-ray model can return infinite loss**, when a gain function zeroes both rays or the
   rays cancel exactly. The link module should expect it. It raises ValueError for coincident
   antennas (zero distance at equal heights), for negative heights or distances, and for an
   unknown polarization.
8. Packages added to `pyproject.toml`: none.

## For Michael

1. In the Cumbria flights, did the tags' whips stand up, lie along the ground, or do you not
   know? That decides whether vertical or horizontal polarization (or a mix) applies at the
   tag, which moves the predicted signal by 10 dB or more (item 3 above).
