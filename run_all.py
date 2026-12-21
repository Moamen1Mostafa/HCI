"""
Starts everything with one command:

    python run_all.py                 # hub + camera + gestures + Bluetooth (Phase II)
    python run_all.py --all           # + face ID, emotion, gaze, YOLO objects, $1 skeleton actions
    python run_all.py --face --emotion --objects      # pick services
    python run_all.py --bt-sim        # Bluetooth replaced by the typed simulator
    python run_all.py --no-camera     # without the camera (touch only)
    python run_all.py --headless      # no OpenCV preview windows

Then open http://localhost:8000 in Chrome (press F11 for full screen).
Each part is a separate process; they talk to the hub over TCP sockets. The camera is opened
ONCE by services/camera_server.py and shared with every vision service (Windows allows only one
process per webcam). A service whose model is missing prints how to train it and the rest keeps running.
"""
import argparse
import os
import subprocess
import sys
import time
import webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
os.environ.setdefault("PYTHONUNBUFFERED", "1")  # children print immediately (readable logs)
ap = argparse.ArgumentParser()
ap.add_argument("--no-camera", action="store_true")
ap.add_argument("--no-gesture", action="store_true", help="camera on, but no hand-gesture service")
ap.add_argument("--no-bt", action="store_true")
ap.add_argument("--bt-sim", action="store_true")
ap.add_argument("--face", action="store_true", help="face identification (our model)")
ap.add_argument("--emotion", action="store_true", help="facial expression (our FER-2013 CNN)")
ap.add_argument("--gaze", action="store_true", help="gaze tracking (calibrate from the tablet)")
ap.add_argument("--objects", action="store_true", help="YOLO object detection + tracking (our model)")
ap.add_argument("--actions", action="store_true", help="$1 skeleton actions (wave / clap / push)")
ap.add_argument("--all", action="store_true", help="every service")
ap.add_argument("--headless", action="store_true", help="no preview windows")
ap.add_argument("--camera", type=int, default=None)
ap.add_argument("--no-browser", action="store_true")
args = ap.parse_args()
if args.all:
    args.face = args.emotion = args.gaze = args.objects = args.actions = True

NEEDS = {  # service -> model file it needs (relative to the project)
    "face_service": "models/face_model.pkl", "emotion_service": "models/emotion_cnn.pt",
    "object_service": "models/yolo_restaurant.pt", "action_service": "models/har_templates.json",
}
py = sys.executable
procs = [subprocess.Popen([py, "-m", "hub.hub"], cwd=ROOT)]
time.sleep(1.2)

vision = [] if args.no_camera else (["gesture_service"] if not args.no_gesture else []) + \
    [s for s, on in [("face_service", args.face), ("emotion_service", args.emotion), ("gaze_service", args.gaze),
                     ("object_service", args.objects), ("action_service", args.actions)] if on]
extra = (["--headless"] if args.headless else []) + (["--camera", str(args.camera)] if args.camera is not None else [])
if vision:
    procs.append(subprocess.Popen([py, "-m", "services.camera_server"] + (["--camera", str(args.camera)] if args.camera is not None else []), cwd=ROOT))
    # Wait until the camera server is really sharing frames; a service that starts too early
    # opens the camera itself and can block the server (seen on macOS).
    import socket
    for _ in range(40):
        try:
            socket.create_connection(("127.0.0.1", 5051), timeout=0.5).close()
            break
        except OSError:
            time.sleep(0.25)
    else:
        print("[run_all] camera server not ready after 10 s; services will open the camera themselves")
    for s in vision:
        need = NEEDS.get(s)
        if need and not os.path.exists(os.path.join(ROOT, need)):
            print(f"[run_all] skipping {s}: {need} is missing (see README: Training the models)")
            continue
        procs.append(subprocess.Popen([py, "-m", f"services.{s}"] + extra, cwd=ROOT))
        time.sleep(0.4)
if not args.no_bt and not args.bt_sim:
    procs.append(subprocess.Popen([py, "-m", "services.bluetooth_service"], cwd=ROOT))
if not args.no_browser:
    webbrowser.open("http://localhost:8000")
try:
    if args.bt_sim:  # interactive, so it runs in this window
        subprocess.call([py, "-m", "services.bluetooth_service", "--simulate"], cwd=ROOT)
    else:
        while all(p.poll() is None for p in procs[:1]):
            time.sleep(1)
except KeyboardInterrupt:
    pass
finally:
    for p in procs:
        p.terminate()
