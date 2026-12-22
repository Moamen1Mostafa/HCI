#!/usr/bin/env bash
# Start OLIVE / TABLE with the project's own Python (.venv), whatever environment your terminal has on.
#
#   ./start.sh                 everything (same as: python run_all.py --all)
#   ./start.sh --bt-sim        everything, Bluetooth replaced by typed commands
#   ./start.sh --no-camera     touch only
#   ./start.sh <any run_all.py flags>   e.g. ./start.sh --gaze --face
#
# Stop with Ctrl-C.
set -e
cd "$(dirname "$0")"
PY=".venv/bin/python"
[ -x "$PY" ] || PY=".venv/Scripts/python.exe"   # Windows venv layout

if [ ! -x "$PY" ]; then
  echo "No .venv found. Create it once (needs Python 3.11):"
  echo "  python3.11 -m venv .venv && .venv/bin/pip install torch torchvision && .venv/bin/pip install -r requirements.txt"
  exit 1
fi

VER=$("$PY" -c 'import sys; print("%d.%d" % sys.version_info[:2])')
if [ "$VER" != "3.11" ]; then
  echo "Warning: .venv uses Python $VER; MediaPipe needs 3.11."
fi

# An old copy still running (maybe started with another Python) would hold the ports.
if lsof -iTCP:8000 -sTCP:LISTEN >/dev/null 2>&1 || lsof -iTCP:5050 -sTCP:LISTEN >/dev/null 2>&1; then
  echo "The project is already running (ports 8000/5050 are taken)."
  echo "Stop it first: press Ctrl-C in its terminal, or run:  pkill -f run_all.py; pkill -f 'hub.hub'; pkill -f 'services\.'"
  exit 1
fi

# macOS "AirPlay Receiver" listens on port 5000, the port the Unity AR app uses.
if lsof -nP -iTCP:5000 -sTCP:LISTEN 2>/dev/null | grep -q ControlCe; then
  echo "Note: port 5000 (Unity AR) is taken by macOS AirPlay Receiver. Everything else works."
  echo "      For Unity AR: System Settings → General → AirDrop & Handoff → turn off AirPlay Receiver."
  echo
fi

ARGS=("$@")
[ ${#ARGS[@]} -eq 0 ] && ARGS=(--all)

echo "Python: $("$PY" -c 'import sys; print(sys.executable)')  ($VER)"
echo "Starting: run_all.py ${ARGS[*]}"
echo
echo "  Tablet   http://localhost:8000"
echo "  Staff    http://localhost:8000/staff.html   (mona / 1234)"
echo "  Web AR   http://localhost:8000/ar.html"
echo "  Status   ./check.sh   (in another terminal)"
echo
export PYTHONUNBUFFERED=1
exec "$PY" run_all.py "${ARGS[@]}"
