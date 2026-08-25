# Installation

Python 3.12.11 is recommended. The commands below assume that they are run from the repository root.

## Option 1: use the setup script

Install `uv`, then run:

```bash
./setup_environment.sh
source "$HOME/.venvs/digibatt-d34/bin/activate"
```

The script:

1. Creates the virtual environment.
2. Installs the main requirements.
3. Installs the pinned BDAT and COLD revisions.
4. Runs the unit and contract tests.
5. Runs preflight.

By default, the environment is created at:

```text
$HOME/.venvs/digibatt-d34
```

To use another location:

```bash
DIGIBATT_VENV=/absolute/path/to/venv ./setup_environment.sh
source /absolute/path/to/venv/bin/activate
```

Keeping the environment outside OneDrive or another cloud-synchronised folder is recommended.

## Option 2: use standard venv and pip

On Windows PowerShell, the equivalent automated setup is:

```powershell
.\setup_environment.ps1
.\.venv\Scripts\Activate.ps1
```

This creates `.venv` inside the workflow directory and keeps the dependency
clones in the repository's ignored `.dependencies` directory.

```bash
python3.12 -m venv "$HOME/.venvs/digibatt-d34"
source "$HOME/.venvs/digibatt-d34/bin/activate"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python scripts/install_dependencies.py
python -m unittest discover -s tests -v
python master.py preflight
```

On Windows, activate the environment with:

```powershell
.venv\Scripts\activate
```

A Windows user may prefer to create the environment inside the repository as `.venv`.

## Check the installation

```bash
python --version
python -m unittest discover -s tests -v
python master.py preflight
```

The recommended Python version is 3.12.11. Preflight should finish with `"ok": true`.

## Run the workflow

```bash
python master.py run --run-id d3_4_demo_001
```

Results are written to:

```text
outputs/d3_4_demo_001/
```

The main record of the run is:

```text
outputs/d3_4_demo_001/manifest.json
```

## Repeat the clean dependency test

The repository also includes a separate test that creates fresh BDAT and COLD checkouts in a new environment:

```bash
./scripts/verify_pinned_dependencies.sh
```

The script does not commit or push anything to the upstream repositories.

## Common issues

### `uv` cannot find a virtual environment

Activate the environment before running commands that use `uv pip`:

```bash
source "$HOME/.venvs/digibatt-d34/bin/activate"
```

### A disposable test directory already exists

The clean dependency test will not overwrite an earlier test directory. Move or remove the old disposable directory before running the script again.

### The process is killed before Python starts

Create a new local virtual environment outside the cloud-synchronised project folder and test it with:

```bash
python -S -c "print('Python works')"
```
