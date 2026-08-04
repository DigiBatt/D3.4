# Dependencies

The workflow uses fixed BDAT and COLD revisions so that another user can reproduce the tested setup.

## Pinned revisions

### BDAT

- Version: `0.28.0`
- Repository: `https://github.com/DigiBatt/bdat.git`
- Commit: `8fe5277e61d7128d7ca920effb05e1cc20ca2ba5`

### COLD

- Version: `0.1.0`
- Repository: `https://github.com/DigiBatt/cold.git`
- Commit: `0e7a4b5e107531d949c3eaa0cd8b9027e601b2bf`

The exact values are stored in:

```text
dependencies/dependencies.lock.toml
```

## Patch files

These files are included:

```text
dependencies/patches/bdat-d3.4.patch
dependencies/patches/cold-d3.4.patch
```

Both files are empty. The full D3.4 workflow passed with clean upstream checkouts, so no local BDAT or COLD source changes are required.

## Installation

The command below clones the pinned revisions and installs them into the active environment:

```bash
python scripts/install_patched_dependencies.py
```

The default clone location is:

```text
$HOME/Developer/DigiBatt_D3_4_dependencies
```

This location is outside the D3.4 repository. It can be changed with the script option:

```bash
python scripts/install_patched_dependencies.py \
  --source-root /absolute/path/to/dependency-clones
```

The installer sets the push URL of each dependency clone to `DISABLED`. It does not run `git add`, `git commit` or `git push`.

## Verification

Check the installed locations with:

```bash
python -c "import bdat; print(bdat.__file__)"
python -c "import cold; print(cold.__file__)"
```

Then run:

```bash
python -m unittest discover -s tests -v
python master.py preflight
```

A complete clean-upstream test is available as:

```bash
./scripts/test_unpatched_upstream_dependencies.sh
```

## Updating a dependency

Do not change a commit hash without repeating the complete test sequence:

1. Update `dependencies/dependencies.lock.toml`.
2. Create a fresh environment.
3. Install the new pinned revisions.
4. Run the unit and contract tests.
5. Run preflight.
6. Run the complete workflow.
7. Update the evidence and README only after the run passes.
