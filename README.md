# D3.4 – Digital twin integration

This repository accompanies DigiBatt deliverable D3.4. It contains the tested
Python workflow used to connect battfeed, BDAT, PyBOP, PyBaMM, SALib, BattINFO and
battwin, together with notebooks from the earlier D2.2 work updated for
PyBOP 26.3.

The repository demonstrates software integration and traceable data
exchange across the battery digital twin toolchain. The default workflow uses
simulated input data and does not start laboratory equipment as of now.

## Repository structure

The repository has three main parts.

### Main D3.4 workflow

[`DigiBatt_D3_4_master_workflow/`](DigiBatt_D3_4_master_workflow/)

This is the main tested D3.4 integration workflow. It contains:

- the end-to-end Python workflow;
- workflow configuration;
- JSON schemas and contract tests;
- environment and dependency installation scripts;
- pinned BDAT revision;
- selected evidence from successful runs.

Detailed instructions are provided in the
[workflow README](DigiBatt_D3_4_master_workflow/README.md).

### Example with a real cell

[`CG50_example/`](CG50_example/)

The twin of a measured BAK N21700CG-50 cell. The cell and its rate test are read
from the project database, an equivalent circuit is fitted to two discharges, and
the twin predicts the other three. The results are written as BattINFO records,
and the twin is exported as an FMU for Simulink. Details are in the
[README of the example](CG50_example/README.md).

### D2.2 PyBOP 26.3 upgrade

[`D2_2_PyBOP_26_3_upgrade/`](D2_2_PyBOP_26_3_upgrade/)

This folder contains development notebooks and supporting files derived from
the earlier D2.2 work and updated for PyBOP 26.3. It includes examples for:

- ECM parameter fitting;
- PyBaMM forward simulation;
- SALib sensitivity analysis;
- design of experiments.

These notebooks support the D3.4 work but are separate from the automated
master workflow.

## Dependency handling

BDAT is not copied into this repository.

The workflow installs the exact tested upstream revision recorded in:

[`DigiBatt_D3_4_master_workflow/dependencies/dependencies.lock.toml`](DigiBatt_D3_4_master_workflow/dependencies/dependencies.lock.toml)

The complete workflow was also tested using a clean, unmodified BDAT
checkout.

## Verification status

The repository was verified on 15 December 2026 using Python 3.12.11.

The following checks completed successfully:

- eight unit and contract tests;
- workflow preflight;
- battfeed simulator acquisition;
- BDAT data structuring;
- cached parameter loading;
- PyBaMM forward simulation;
- SALib sensitivity analysis;
- design-of-experiments processing;
- JSON test-request validation;
- BattINFO record generation;
- battwin envelope generation;
- manifest and provenance recording.

Selected output files from the successful runs are available in:

[`DigiBatt_D3_4_master_workflow/evidence/`](DigiBatt_D3_4_master_workflow/evidence/)

## Container

One container holds the main workflow and the example. From the repository root:

```bash
docker build -t digibatt-d34 .
docker run --name d34 digibatt-d34
docker cp d34:/work/results .
```

Add `workflow` or `example` to the second command to run only one of them. The
example needs a network connection, because it reads from the project database.
The container is built and run on GitHub when one of its parts is changed.

## Quick start

Python 3.12.11 is recommended.

```bash
cd DigiBatt_D3_4_master_workflow

./setup_environment.sh
source "$HOME/.venvs/digibatt-d34/bin/activate"

python -m unittest discover -s tests -v
python master.py preflight
python master.py run --run-id d3_4_demo_001
```
