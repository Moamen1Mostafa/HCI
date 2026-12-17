"""
Starts everything with one command:

    python run_all.py                 # hub + camera + Bluetooth
    python run_all.py --bt-sim        # Bluetooth replaced by the typed simulator
    python run_all.py --no-camera     # without the camera (touch only)

Then open http://localhost:8000 in Chrome (press F11 for full screen).
Each part is a separate process; they talk to the hub over TCP sockets.
"""
import argparse
import subprocess
import sys
import time
import webbrowser

ap = argparse.ArgumentParser()
ap.add_argument("--no-camera", action="store_true")
ap.add_argument("--no-bt", action="store_true")
ap.add_argument("--bt-sim", action="store_true")
args = ap.parse_args()

py = sys.executable
procs = [subprocess.Popen([py, "-m", "hub.hub"])]
time.sleep(1.2)
if not args.no_camera:
    procs.append(subprocess.Popen([py, "-m", "services.gesture_service"]))
if not args.no_bt and not args.bt_sim:
    procs.append(subprocess.Popen([py, "-m", "services.bluetooth_service"]))
webbrowser.open("http://localhost:8000")
try:
    if args.bt_sim:  # interactive, so it runs in this window
        subprocess.call([py, "-m", "services.bluetooth_service", "--simulate"])
    else:
        while all(p.poll() is None for p in procs[:1]):
            time.sleep(1)
except KeyboardInterrupt:
    pass
finally:
    for p in procs:
        p.terminate()
