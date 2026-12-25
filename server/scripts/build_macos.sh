#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
find . -name '._*' -delete || true

PYTHON_BIN="$(command -v python3.12 || command -v python3.11 || command -v python3)"
# ~/.cache/loro-build-venv, or the one made before the rename to Loro (see scripts/cache_dir.sh).
. ../scripts/cache_dir.sh
VENV_DIR="$(cache_dir build-venv)"
# The real folder: newer Pythons refuse to (re)create a venv through a symlink (loro-build-venv -> voxnode-build-venv).
[ -L "$VENV_DIR" ] && VENV_DIR="$(cd "$VENV_DIR" && pwd -P)"
"$PYTHON_BIN" -m venv "$VENV_DIR"
source "$VENV_DIR/bin/activate"
pip install --upgrade pip
pip install -r requirements-dev.txt

pyinstaller --noconfirm --clean loro.spec
echo "Built macOS bundle at: $(pwd)/dist/Loro.app"
