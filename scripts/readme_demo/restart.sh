#!/bin/sh
# Restarts only the demo server (same data, same conversations): for changes in demo_server.py.
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
. "$ROOT/scripts/cache_dir.sh"
for pid in $(lsof -tnP -iTCP:8799 -sTCP:LISTEN 2>/dev/null); do
  if ps eww -p "$pid" 2>/dev/null | grep -q "lo-demo"; then kill -9 "$pid"; fi
done
sleep 1
cd /tmp/lo-demo
DEMO_DEBUG=/tmp/lo-demo/prompts PYTHONUNBUFFERED=1 nohup "$(cache_dir server-venv)/bin/python" "$HERE/demo_server.py" /tmp/lo-demo/data /Users/Shared/projects/taskly 8799 > /tmp/lo-demo/server.log 2>&1 &
for _ in 1 2 3 4 5 6 7 8 9 10; do curl -s -o /dev/null http://127.0.0.1:8799/welcome && break; sleep 1; done
