# D2.2 PyBOP 26.3 upgrade

This folder contains notebooks and supporting files developed from the earlier
DigiBatt D2.2 work and updated for PyBOP 26.3.

The material supports the D3.4 integration work but is kept separate from the
main automated workflow.

## Contents

- `extract_parquet.py` collects individual HPPC pulses from experiment.
- `notebooks/` contains parameter fitting, forward simulation, sensitivity
  analysis and design-of-experiments examples.
- `data/` contains the battery information, HPPC data and OCV data used by the
  notebooks.
- `results/` contains a saved ECM fitting result.

The tested automated workflow is in
`DigiBatt_D3_4_master_workflow/`.
