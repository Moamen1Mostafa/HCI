#!/usr/bin/env bash
# Show the project's status: Python environment, running services, and every rubric item.
cd "$(dirname "$0")"
PY=.venv/bin/python; [ -x "$PY" ] || PY=.venv/Scripts/python.exe   # Windows venv layout
if [ ! -x "$PY" ]; then echo "No .venv found — see START_HERE.md (Setup)."; exit 1; fi
exec "$PY" -W ignore -m tools.check_status
