#!/bin/sh
# Stand-in for every engine binary on the isolated test servers (see scripts/isolated_server_config.py).
# It never reaches a real engine: it answers the version check and fails every turn with a clear message.
case "${1:-}" in
  --version|-v|version) echo "0.0.0 (Loro test fake engine)"; exit 0 ;;
esac
echo "Loro test server: no real engines here; this is the fake engine (scripts/fake_engine.sh)." >&2
exit 1
