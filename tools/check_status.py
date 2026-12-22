"""
One-screen project status: the Python environment, what is running, and every Phase IV rubric item.

    ./check.sh                       (or: .venv/bin/python -m tools.check_status; Windows: .venv\\Scripts\\python -m tools.check_status)

Only reads files; changes nothing.
"""
import glob
import json
import os
import pickle
import sqlite3
import subprocess
import sys

from common.protocol import ROOT

OK, WARN, BAD = "✅", "⚠️ ", "❌"
rows = []


def p(*parts):
    return os.path.join(ROOT, *parts)


def add(mark, item, text, todo=None):
    rows.append((mark, item, text, todo))


def db_count(sql):
    path = p("data", "restaurant.db")
    if not os.path.exists(path):
        return None
    try:
        with sqlite3.connect(path) as con:
            return con.execute(sql).fetchone()[0]
    except sqlite3.Error:
        return None


# ---------------------------------------------------------------- environment
def environment():
    print("Environment")
    ver = "%d.%d" % sys.version_info[:2]
    in_venv = os.path.realpath(sys.prefix) == os.path.realpath(p(".venv"))
    print(f"  {OK if ver == '3.11' else BAD} Python {ver}  {sys.executable}")
    if not in_venv:
        print(f"  {WARN} not the project's .venv — run ./check.sh / ./start.sh instead")
    missing = []
    for mod in ("cv2", "mediapipe", "torch", "ultralytics", "face_recognition", "sklearn", "statsmodels"):
        try:
            __import__(mod)
        except Exception:
            missing.append(mod)
    print(f"  {BAD} missing packages: {', '.join(missing)}" if missing else f"  {OK} all key packages import")


def running():
    print("\nRunning now")
    try:
        if sys.platform == "win32":  # no `ps -A` on Windows: ask PowerShell for every command line
            cmd = ["powershell", "-NoProfile", "-Command",
                   "Get-CimInstance Win32_Process | ForEach-Object { $_.CommandLine }"]
        else:
            cmd = ["ps", "-Ao", "args"]
        ps = subprocess.run(cmd, capture_output=True, text=True).stdout.splitlines()
    except Exception:
        print("  (could not list processes)")
        return
    procs = [l for l in ps if ROOT in l or "-m services." in l or "-m hub.hub" in l or "run_all.py" in l]
    hub = [l for l in procs if "-m hub.hub" in l]
    if not hub:
        print(f"  {WARN} not running — start with ./start.sh")
        return
    py = hub[0].split(" -m hub.hub")[0].strip().strip('"')  # the path may contain spaces
    norm = py.replace("\\", "/").lower()
    good = ".venv/bin/python" in norm or ".venv/scripts/python" in norm  # macOS/Linux or Windows venv
    print(f"  {OK if good else BAD} hub running with {py}" + ("" if good else "  <- wrong Python: stop it and use ./start.sh"))
    names = ["camera_server", "gesture_service", "face_service", "emotion_service", "gaze_service",
             "object_service", "action_service", "bluetooth_service"]
    up = [n for n in names if any(f"services.{n}" in l for l in procs)]
    down = [n for n in names if n not in up]
    print(f"  {OK} up:   {', '.join(up) or '-'}")
    if down:
        print(f"  {WARN} down: {', '.join(down)}  (crashed, missing model, or not started with --all)")


# ---------------------------------------------------------------- rubric items
def rubric():
    n = db_count("SELECT COUNT(*) FROM context_content")
    add(OK, "1  CRUD context content (2)", f"{n if n is not None else '?'} content rows; staff page → Context content")

    add(OK, "2  Scenario service (1)", "hub/scenario.py, 11 stages; unit-tested")

    unity = os.path.exists(p("ar_unity", "ProjectSettings"))
    airplay = False  # only macOS has the AirPlay Receiver on port 5000; lsof/sh may not exist elsewhere
    if sys.platform == "darwin":
        try:
            airplay = "ControlCe" in subprocess.run(["sh", "-c", "lsof -nP -iTCP:5000 -sTCP:LISTEN 2>/dev/null"],
                                                     capture_output=True, text=True).stdout
        except OSError:
            pass
    port_note = "; port 5000 taken by macOS AirPlay Receiver (turn it off for Unity)" if airplay else ""
    if unity:
        add(WARN if airplay else OK, "3  AR object (2)", "Unity project set up in ar_unity/" + port_note)
    else:
        add(WARN, "3  AR object (2)", "C# scripts only; Unity project not created yet (web AR fallback works)" + port_note,
            "Set up Unity + Vuforia: ar_unity/README.md (~20 min)"
            + (". First turn off AirPlay Receiver (System Settings → General → AirDrop & Handoff)" if airplay else ""))

    model_item("4  YOLO (1)", "yolo_restaurant.pt", metric("yolo_restaurant", "mAP50", "mAP50"))

    have = [f for f in ("har_templates.json", "object_action_templates.json") if os.path.exists(p("models", f))]
    add(OK if len(have) == 2 else BAD, "5  $1 actions (1)", f"{len(have)}/2 template files (skeleton + objects)")

    face()
    model_item("7  Emotion (1)", "emotion_cnn.pt", metric("emotion_cnn", "accuracy", "test accuracy", pct=True))
    gaze()

    pids = db_count("SELECT COUNT(DISTINCT pid) FROM exp_trials") or 0
    csvs = glob.glob(p("experiments", "data", "*.csv"))
    if pids >= 5:
        add(OK, "9  Experiments, 5 users (1)", f"{pids} participants recorded")
    else:
        add(BAD if pids == 0 else WARN, "9  Experiments, 5 users (1)", f"{pids}/5 participants recorded",
            "Run the study: experiments/README.md (tablet → Context panel → Experiment mode)")

    if os.path.exists(p("reports", "experiment_results.md")):
        add(OK, "10 ANOVA results (2)", "reports/experiment_results.md exists")
    else:
        add(BAD, "10 ANOVA results (2)", "no reports/experiment_results.md" + ("" if csvs else " (no exported data yet)"),
            "After the study: python -m tools.export_experiments && python -m analysis.analyze_experiments")

    ok = os.path.exists(p("reports", "heuristic_evaluation.md"))
    add(OK if ok else BAD, "11 Heuristic evaluation (1)", "reports/heuristic_evaluation.md" if ok else "missing")


def metric(name, key, label, pct=False):
    try:
        v = json.load(open(p("reports", "metrics", name + ".json")))[key]
        return f"{label} {v * 100:.1f} %" if pct else f"{label} {v:.3f}"
    except Exception:
        return "no metrics file"


def model_item(item, fname, note):
    if os.path.exists(p("models", fname)):
        add(OK, item, f"models/{fname} ({note})")
    else:
        add(BAD, item, f"models/{fname} missing", "Copy models/ from the dev laptop, or retrain (README)")


def face():
    item = "6  Face ID (1)"
    path = p("models", "face_model.pkl")
    if not os.path.exists(path):
        add(BAD, item, "models/face_model.pkl missing", "Enroll + train: python -m tools.enroll_face --name <Name>")
        return
    try:
        with open(path, "rb") as f:
            labels = set(pickle.load(f).get("labels", []))
    except Exception:
        labels = set()
    real = sorted(l for l in labels if not str(l).startswith("lfw_"))
    folders = sorted(os.path.basename(d) for d in glob.glob(p("datasets", "faces", "*")) if os.path.isdir(d))
    new = [f for f in folders if f not in real]
    extra = f"; enrolled but not trained yet: {', '.join(new)} (retrain)" if new else ""
    if len(real) >= 2:
        add(OK, item, f"knows {', '.join(real)}{extra}")
    else:
        add(WARN, item, f"real people in model: {', '.join(real) or 'none'} (+ LFW stand-ins){extra}",
            "Get teammates' face photos into datasets/faces/<Name>/, then: python -m training.train_face --purge-photos")


def gaze():
    item = "8  Gaze (2)"
    models = [m for m in glob.glob(p("models", "gaze_*.pkl"))]
    metrics = sorted(glob.glob(p("reports", "metrics", "gaze_*.json")))
    if not models:
        add(BAD, item, "not calibrated yet",
            "./start.sh → tablet → Context panel → Calibrate gaze; note the error for the report")
        return
    err = ""
    if metrics:
        try:
            m = json.load(open(metrics[-1]))
            px = m.get("error_px") or m.get("test_error_px") or m.get("mean_error_px")
            deg = m.get("error_deg") or m.get("test_error_deg") or m.get("mean_error_deg")
            if px:
                err = f", error {float(px):.0f} px" + (f" / {float(deg):.1f}°" if deg else "")
        except Exception:
            pass
    users = sorted(os.path.basename(m)[5:-4] for m in models if not m.endswith("gaze_latest.pkl"))
    add(OK, item, f"calibrated: {', '.join(users) or 'latest'}{err}; heatmap on staff → Attention")


def main():
    environment()
    running()
    rubric()
    print("\nRubric (Phase IV, 15 marks)")
    w = max(len(r[1]) for r in rows)
    for mark, item, text, _ in rows:
        print(f"  {mark} {item.ljust(w)}  {text}")
    order = {"8": 0, "6": 1, "4": 1, "7": 1, "3": 2, "9": 3, "10": 4}  # easiest first
    todo = sorted(((item, t) for _, item, _, t in rows if t), key=lambda r: order.get(r[0].split()[0], 9))
    if todo:
        print("\nTo do (easiest first)")
        for i, (item, t) in enumerate(todo, 1):
            print(f"  {i}. [{item.split('(')[0].strip()}] {t}")
    else:
        print("\nEverything is done.")


if __name__ == "__main__":
    main()
