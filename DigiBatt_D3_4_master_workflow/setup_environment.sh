#!/usr/bin/env bash
set -euo pipefail

# Creates the DigiBatt D3.4 Python environment outside the repository.
# Set DIGIBATT_VENV to use a different location.
#
# Example:
#   DIGIBATT_VENV=/absolute/path/to/venv ./setup_environment.sh

VENV_PATH=${DIGIBATT_VENV:-$HOME/.venvs/digibatt-d34}

if ! command -v uv >/dev/null 2>&1; then
  echo "uv is required. Install uv and run this script again." >&2
  exit 2
fi

uv python install 3.12.11

if [[ ! -x "$VENV_PATH/bin/python" ]]; then
  uv venv "$VENV_PATH" --python 3.12.11
fi

source "$VENV_PATH/bin/activate"

uv pip install ipykernel
uv pip install -r requirements.txt

# Installs the exact BDAT and COLD revisions recorded in
# dependencies/dependencies.lock.toml.
python scripts/install_patched_dependencies.py

python -m unittest discover -s tests -v
python master.py preflight

echo
echo "Environment setup completed."
echo "Activate it with:"
echo "source \"$VENV_PATH/bin/activate\""
