# Signals from the Ground

A 36-page reader on the problem and the propagation theory behind uavrt_sim and rf_prop, written
for Michael (a dynamics and controls engineer, not an RF engineer) on 11 December 2026. The PDF
here is the pages one at a time; `impose.py` makes the fold-in-half version for printing.

- `main.tex` with `part3.tex` to `part6.tex`: the text. Build with `pdflatex main.tex` twice.
- `figs.py`: draws `fig/*.pdf` from the model code and prints the numbers the text quotes. It was
  written at uavrt_sim commit c0b68d4, before the split: its imports (`uavrt_sim.models...`) and
  two field names (`TagCoverSpec`, `tag.id`) need rf_prop's names to run again
  (`docs/INTERFACES.md` section 6 maps them).

The numbers describe the model at that commit and the validation report of 8 December 2026.
Nothing since then changes them (the split's rerun gave identical predictions), but check before
reusing them after a model change.
