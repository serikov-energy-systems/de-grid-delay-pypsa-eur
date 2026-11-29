#!/usr/bin/env bash
# Run the study's own Python code inside the PyPSA-Eur environment.
# Usage: ./run_python.sh -m grid_delay.run SOLVED_NETWORK OUTPUT_DIR
#        ./run_python.sh -m pytest -q tests
# STUDY_PYTHON is a virtual environment created from the PyPSA-Eur Python with
# --system-site-packages plus pytest, python-pptx and ruff.
set -eu

# machine specific paths (PIXI, PYPSA_EUR_DIR, STUDY_PYTHON) can go into local.env
here="$(cd "$(dirname "$0")" && pwd)"
if [ -f "$here/local.env" ]; then . "$here/local.env"; fi

PYPSA_EUR_DIR="${PYPSA_EUR_DIR:-$HOME/pypsa-eur}"
PIXI="${PIXI:-pixi}"
STUDY_PYTHON="${STUDY_PYTHON:-$here/.venv/Scripts/python.exe}"
export PYTHONUTF8=1

here="$(cygpath -m "$here" 2>/dev/null || echo "$here")"
export PYTHONPATH="$here/src"
cd "$here"
"$PIXI" run --frozen --manifest-path "$PYPSA_EUR_DIR/pixi.toml" "$STUDY_PYTHON" "$@"
