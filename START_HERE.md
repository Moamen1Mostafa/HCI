# START HERE

The short version. The full details for the grader are in `README.md`.

## 1. Run it

```bash
./start.sh
```

That's all. It always uses the project's own Python (`.venv`, Python 3.11), whatever your terminal has on, and starts every service. Stop it with **Ctrl-C**.

Then open:

| What | Where |
|---|---|
| Tablet (customer) | http://localhost:8000 |
| Staff dashboard | http://localhost:8000/staff.html (login `mona` / `1234`) |
| Web AR | http://localhost:8000/ar.html |

Other ways to start: `./start.sh --bt-sim` (no real Bluetooth), `./start.sh --no-camera` (touch only).

> Don't start it with a plain `python run_all.py` from another environment (e.g. `ds`). That Python has no PyTorch, so face, emotion, gaze and YOLO crash quietly.

## 2. What's done and what's left

```bash
./check.sh
```

It shows, on one screen: whether the Python is right, which services are running (and which crashed), every rubric item with ✅ / ⚠️ / ❌, and a to-do list, easiest first. Run it any time you're unsure.

## 3. What each folder is

| Folder | What's in it |
|---|---|
| `web/` | The screens: tablet, staff dashboard, phone game, web AR |
| `hub/` | The central server: database, context rules, adaptive UI, scenario, experiments |
| `services/` | One program per sensor: camera, gestures, face, emotion, gaze, YOLO, $1 actions, Bluetooth |
| `models/` | Trained model files (not in git; share them by Drive/USB) |
| `datasets/` | Downloaded and recorded data (not in git), incl. `faces/<Name>/` for face ID |
| `training/` | Scripts that train each model |
| `tools/` | Helpers: enroll a face, heatmaps, export study data, screenshots, `check_status` |
| `analysis/` | The ANOVA script for the study results |
| `experiments/` | How to run the user study: protocol, consent form, script, checklist |
| `reports/` | Technical report, heuristic evaluation, figures, metrics, screenshots |
| `ar_unity/` | Unity + Vuforia scripts and setup guide |
| `docs/` | Demo script, printable guides, the original Phase IV brief |

You'll rarely need anything except `./start.sh`, `./check.sh`, the tablet and the staff page.

## 4. The remaining jobs, step by step

**Gaze calibration (item 8, 2 marks, ~2 min)**
1. `./start.sh`
2. Tablet → 🧠 Context panel (bottom right) → **Calibrate gaze** → follow the dots with your eyes.
3. Write down the error it shows. Screenshot the heatmap on staff → **Attention**.

**Face ID with real teammates (item 6)**
1. Each teammate puts ~30–40 face photos in `datasets/faces/<Name>/`, either from `python -m tools.enroll_face --name <Name>` on their laptop or as selfies from different angles.
2. When everyone is in, retrain once: `.venv/bin/python -m training.train_face --purge-photos`

**Unity AR (item 3, 2 marks)**: follow `ar_unity/README.md` (~20 min plus installs).

**User study (item 9) → ANOVA (item 10), 3 marks**
1. Follow `experiments/README.md` with 5 real people: tablet → Context panel → **Experiment mode**.
2. Afterwards:
   ```bash
   .venv/bin/python -m tools.export_experiments
   .venv/bin/python -m analysis.analyze_experiments
   ```
   This writes `reports/experiment_results.md` with the ANOVA results.

## Setup on a new laptop (once)

```bash
python3.11 -m venv .venv
.venv/bin/pip install torch torchvision
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install --no-deps face_recognition git+https://github.com/ageitgey/face_recognition_models
```

Then copy the `models/` folder from a teammate, and run `./check.sh`.
