#!/bin/sh
# Project actions run by Loro's MCP tool (see .loro.json). Usage: loro-check.sh lint|test|build
set -e
cd "$(dirname "$0")/.."
LORO_VENV="${LORO_VENV:-${VOXNODE_VENV:-}}"  # compat: old name of the variable

. "$PWD/scripts/cache_dir.sh"

# First match wins: PATH, then $LORO_VENV, a local .venv, build cache venv, or Homebrew.
tool() {
    for dir in "$LORO_VENV" "$PWD/.venv" "$PWD/server/.venv" "$(cache_dir build-venv)"; do
        [ -n "$dir" ] && [ -x "$dir/bin/$1" ] && { echo "$dir/bin/$1"; return; }
    done
    for bin in "/opt/homebrew/bin/$1" "/usr/local/bin/$1"; do
        [ -x "$bin" ] && { echo "$bin"; return; }
    done
    command -v "$1" || { echo "No encuentro $1" >&2; return 1; }
}

# Run just the Python suite from the repository root with:
# PYTHONPATH="$PWD/server" python -m unittest discover -s server/tests

# Python with the server's dependencies installed.
server_python() {
    for py in "${LORO_VENV:+$LORO_VENV/bin/python}" "$PWD/.venv/bin/python" "$PWD/server/.venv/bin/python" \
              "$(cache_dir server-venv)/bin/python"; do
        # An empty LORO_VENV must not become "/bin/python": on a clean machine that is the system Python, without the dependencies.
        [ -n "$py" ] && [ -x "$py" ] && { echo "$py"; return; }
    done
    command -v python3
}

case "$1" in
    lint)
        "$(tool ruff)" check server/loro_api server/tests
        "$(tool mypy)" server/loro_api
        if OXLINT=$(tool oxlint 2>/dev/null); then
            HTML_JS_DIR=$(mktemp -d)
            trap 'rm -rf "$HTML_JS_DIR"' EXIT
            "$(server_python)" -c '
import pathlib, re, sys
out = pathlib.Path(sys.argv[1])
for html in sorted(pathlib.Path("server/loro_api/web").glob("*.html")):
    text = html.read_text("utf-8")
    scripts = [m.group(1) for m in re.finditer(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", text, re.S | re.I)]
    if scripts:
        (out / f"{html.stem}.js").write_text("\n;\n".join(scripts), "utf-8")
' "$HTML_JS_DIR"
            "$OXLINT" -c .oxlintrc.json --quiet server/loro_api/web/static "$HTML_JS_DIR"
            rm -rf "$HTML_JS_DIR"
            trap - EXIT
        fi
        ./gradlew --console=plain -q detekt
        ;;
    test)
        PYTHONPATH="$PWD/server" "$(server_python)" -m unittest discover -s server/tests -q
        ./gradlew --console=plain -q testPlayDebugUnitTest
        ;;
    build)
        ./gradlew --console=plain -q assemblePlayDebug
        ;;
    *)
        echo "Uso: $0 lint|test|build" >&2
        exit 2
        ;;
esac
