# DigiBatt D3.4 digital twin workflow

This repository contains the Python workflow prepared for DigiBatt deliverable D3.4. It connects battfeed, BDAT, PyBOP, PyBaMM, SALib, COLD and battwin in one repeatable run.

The default run uses the battfeed simulator and a cached ECM parameter file. It checks that data and results can move through the full tool chain.

## What the workflow does

A normal run completes these steps:

1. Collects a short simulated dataset with battfeed.
2. Writes the data in Battery Data Format and processes it with BDAT.
3. Loads cached ECM parameters, or runs a fresh PyBOP fit when configured.
4. Runs a PyBaMM forward simulation.
5. Runs a small SALib sensitivity calculation.
6. Runs the D3.3-style design-of-experiments step.
7. Creates and validates a JSON test request.
8. Creates a COLD JSON-LD record.
9. Creates and validates a battwin envelope.
10. Writes a manifest with versions, checksums and stage status.

## What has been tested

The workflow was tested on 4 August 2026 with Python 3.12.11 and clean checkouts of:

- BDAT 0.28.0, commit `8fe5277e61d7128d7ca920effb05e1cc20ca2ba5`
- COLD 0.1.0, commit `0e7a4b5e107531d949c3eaa0cd8b9027e601b2bf`

Seven unit and contract tests passed, preflight passed, and the full workflow completed from battfeed acquisition to the battwin envelope. No changes to the BDAT or COLD source code were needed. Selected output files from the successful runs are kept in `evidence/`.

## Installation

Python 3.12.11 is recommended. Keep the virtual environment outside OneDrive or another cloud-synchronised folder.

### Using uv

From the repository root:

```bash
./setup_environment.sh
source "$HOME/.venvs/digibatt-d34/bin/activate"
```

The setup script creates the environment, installs the requirements, installs the pinned BDAT and COLD revisions, runs the tests and runs preflight.

### Using standard venv and pip

On Windows PowerShell, use the automated setup:

```powershell
.\setup_environment.ps1
.\.venv\Scripts\Activate.ps1
```

```bash
python3.12 -m venv "$HOME/.venvs/digibatt-d34"
source "$HOME/.venvs/digibatt-d34/bin/activate"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python scripts/install_dependencies.py
python -m unittest discover -s tests -v
python master.py preflight
```

The dependency installer uses the exact clean upstream revisions recorded in `dependencies/dependencies.lock.toml`. No BDAT or COLD source-code modifications are required.

More detail is available in `docs/INSTALLATION.md`.

## Run the workflow

```bash
source "$HOME/.venvs/digibatt-d34/bin/activate"
python master.py run --run-id d3_4_demo_001
```

The results are written under `outputs/<run-id>/`. Each run includes a `manifest.json` file.

### Local battfeed profile API stub

Until an official battfeed profile endpoint is available, the HTTP integration
can be tested with the local reference stub. It can expose historical profiles
derived from battfeed-generated BDF files:

```powershell
python -m hybrid_testing.service `
    --bdf-dir path\to\historical_bdf_files `
    --store outputs\generated_profiles.json
```

The stub converts each `*.bdf.csv` file with the same BDAT step detection used
by the master workflow. The resulting `TestProfile.protocol` uses the existing
step fields from `schemas/test_request.schema.json`, including its BDF current
sign convention. Historical BDF profiles have no objective value until the
master evaluates them with the shared DoE objective. The JSON store remains
separate and is reserved for proposed or generated profiles sent through
`POST /profiles`.

After the master DoE stage has generated a candidate, the `Hybrid Testing
profile selection` stage evaluates every retrieved historical profile with the
same Sobol objective. BDF currents are converted to the PyBaMM sign convention
at this scoring boundary. For a multi-step historical protocol, the current
implementation uses the mean of the per-step objective values. The objective is
maximised and, following the original Hybrid Testing Pipeline rule, a historical
profile wins an exact tie. The complete comparison is written to
`outputs/<run-id>/hybrid/selection_result.json`. When `write_back = true` and
the generated candidate wins, the same stage stores it through `POST /profiles`.
Historical winners are not posted again. The `write_back` object in the result
records whether the request was performed.

Useful checks are:

```bash
python -m unittest discover -s tests -v
python master.py preflight
```

## Configuration

The main settings are in `workflow_config.toml`.

The default parameter mode is `cached`. To run a fresh PyBOP fit, set:

```toml
[parameterisation]
mode = "fresh"
```

Then set the input file and column names under `[parameterisation.fresh_fit]`.

The default DoE model is SPM so that the integration run finishes quickly. Use a suitable model and sample size before treating the DoE result as a scientific result.

## Test request and hardware handover

The workflow writes a JSON test request and validates it against `schemas/test_request.schema.json`.

Hardware submission is disabled by default. The laboratory integration should implement this function in `trigger_interface.py`:

```python
def submit_test_request(request):
    ...
```

Operator approval and laboratory safety checks are still required before any physical test is started.

## Repository contents

- `master.py` — main workflow
- `workflow_config.toml` — workflow settings
- `trigger_interface.py` — laboratory handover point
- `schemas/` — JSON test-request schema
- `tests/` — unit and contract tests
- `dependencies/` — pinned BDAT and COLD revisions
- `scripts/` — environment and dependency checks
- `evidence/` — selected files from successful runs
- `docs/` — installation and dependency notes

## Current limits

The completed work shows software-level integration using simulated input data. It does not yet show automatic execution on a physical cycler, and it does not prove that the default ECM or DoE settings are suitable for a real cell.
