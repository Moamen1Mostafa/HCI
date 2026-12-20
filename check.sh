#!/usr/bin/env bash
# Show the project's status: Python environment, running services, and every rubric item.
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then echo "No .venv found — see START_HERE.md (Setup)."; exit 1; fi
exec .venv/bin/python -W ignore -m tools.check_status
