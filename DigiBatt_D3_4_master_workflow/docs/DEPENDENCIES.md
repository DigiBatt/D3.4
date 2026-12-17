# Dependencies

The workflow uses a fixed BDAT revision so that another user can reproduce the tested setup.

## Pinned revision

### BDAT

- Version: `0.28.0`
- Repository: `https://github.com/DigiBatt/bdat.git`
- Commit: `8fe5277e61d7128d7ca920effb05e1cc20ca2ba5`

The exact values are stored in:

```text
dependencies/dependencies.lock.toml
```

All other packages, including BattINFO, are installed from PyPI with the versions in `requirements.txt`.

## Installation

The command below clones the pinned revision and installs it into the active environment:

```bash
python scripts/install_dependencies.py
```

The default clone location is:

```text
$HOME/Developer/DigiBatt_D3_4_dependencies
```

This location is outside the D3.4 repository. It can be changed with the script option:

```bash
python scripts/install_dependencies.py \
  --source-root /absolute/path/to/dependency-clones
```

The installer sets the push URL of each dependency clone to `DISABLED`. It does not run `git add`, `git commit` or `git push`.

## Verification

Check the installed locations with:

```bash
python -c "import bdat; print(bdat.__file__)"
python -c "import battinfo; print(battinfo.__version__)"
```

Then run:

```bash
python -m unittest discover -s tests -v
python master.py preflight
```

A complete clean-upstream test is available as:

```bash
./scripts/verify_pinned_dependencies.sh
```

## Updating a dependency

Do not change a commit hash without repeating the complete test sequence:

1. Update `dependencies/dependencies.lock.toml`.
2. Create a fresh environment.
3. Install the new pinned revision.
4. Run the unit and contract tests.
5. Run preflight.
6. Run the complete workflow.
7. Update the evidence and README only after the run passes.
