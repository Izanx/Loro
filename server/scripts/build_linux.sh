#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

# ~/.cache/loro-build-venv, or the one made before the rename to Loro (see scripts/cache_dir.sh).
. ../scripts/cache_dir.sh
VENV_DIR="$(cache_dir build-venv)"
python3 -m venv "$VENV_DIR"
source "$VENV_DIR/bin/activate"
pip install --upgrade pip
pip install -r requirements-dev.txt

pyinstaller --noconfirm --clean loro.spec
echo "Built Linux binary at: $(pwd)/dist/loro-api"
