#!/bin/sh
exec /opt/homebrew/bin/python3.12 "$(dirname "$0")/fake_claude.py" "$@"
