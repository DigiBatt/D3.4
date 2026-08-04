#!/usr/bin/env bash
set -euo pipefail

D34_ROOT="${DIGIBATT_D34_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
TEST_ROOT="${DIGIBATT_UPSTREAM_TEST_ROOT:-$HOME/Developer/DigiBatt_D3_4_upstream_test}"
TEST_VENV="${DIGIBATT_UPSTREAM_TEST_VENV:-$HOME/.venvs/digibatt-d34-upstream-test}"

BDAT_REPOSITORY="https://github.com/DigiBatt/bdat.git"
BDAT_COMMIT="8fe5277e61d7128d7ca920effb05e1cc20ca2ba5"
COLD_REPOSITORY="https://github.com/DigiBatt/cold.git"
COLD_COMMIT="0e7a4b5e107531d949c3eaa0cd8b9027e601b2bf"

[[ -f "$D34_ROOT/master.py" ]] || { echo "master.py not found under $D34_ROOT" >&2; exit 2; }
[[ ! -e "$TEST_ROOT" ]] || { echo "$TEST_ROOT already exists" >&2; exit 2; }
[[ ! -e "$TEST_VENV" ]] || { echo "$TEST_VENV already exists" >&2; exit 2; }

mkdir -p "$TEST_ROOT" "$(dirname "$TEST_VENV")"

git clone "$BDAT_REPOSITORY" "$TEST_ROOT/bdat"
git -C "$TEST_ROOT/bdat" checkout --detach "$BDAT_COMMIT"
git -C "$TEST_ROOT/bdat" remote set-url --push origin DISABLED

git clone "$COLD_REPOSITORY" "$TEST_ROOT/cold"
git -C "$TEST_ROOT/cold" checkout --detach "$COLD_COMMIT"
git -C "$TEST_ROOT/cold" remote set-url --push origin DISABLED

uv venv "$TEST_VENV" --python 3.12.11
source "$TEST_VENV/bin/activate"

cd "$D34_ROOT"
uv pip install -r requirements.txt
uv pip install -e "$TEST_ROOT/bdat"
uv pip install -e "$TEST_ROOT/cold"
uv pip check

python - <<'PY'
import bdat, cold
print("BDAT:", bdat.get_version(), bdat.__file__)
print("COLD:", cold.__version__, cold.__file__)
PY

python -m unittest discover -s tests -v
python master.py preflight

RUN_ID="upstream_unpatched_$(date -u +%Y%m%dT%H%M%SZ)"
python master.py run --run-id "$RUN_ID"

echo "SUCCESS: clean upstream BDAT and COLD completed the D3.4 workflow."
echo "No dependency patches are required for this tested workflow."
git -C "$TEST_ROOT/bdat" remote -v
git -C "$TEST_ROOT/cold" remote -v
