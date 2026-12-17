#!/bin/sh
# Rebuilds the demo from nothing: stops its server, recreates /tmp/lo-demo, starts the server on 8799 and seeds it.
#   scripts/readme_demo/reset.sh        (token: demo-token-0123456789abcdef)
set -eu
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
. "$ROOT/scripts/cache_dir.sh"
for pid in $(lsof -tnP -iTCP:8799 -sTCP:LISTEN 2>/dev/null); do
  if ps eww -p "$pid" 2>/dev/null | grep -q "lo-demo"; then kill -9 "$pid"; fi
done
sleep 1
rm -rf /tmp/lo-demo /Users/Shared/projects/taskly && mkdir -p /tmp/lo-demo/home /Users/Shared/projects
"$(cache_dir build-venv)/bin/python" "$HERE/make_project.py" /Users/Shared/projects/taskly >/dev/null
cd /tmp/lo-demo
DEMO_DEBUG=/tmp/lo-demo/prompts PYTHONUNBUFFERED=1 nohup "$(cache_dir server-venv)/bin/python" "$HERE/demo_server.py" /tmp/lo-demo/data /Users/Shared/projects/taskly 8799 > /tmp/lo-demo/server.log 2>&1 &
for _ in 1 2 3 4 5 6 7 8 9 10; do curl -s -o /dev/null http://127.0.0.1:8799/welcome && break; sleep 1; done
/opt/homebrew/bin/python3.12 "$HERE/seed.py"
