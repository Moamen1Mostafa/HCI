# OLIVE / TABLE — Interactive Entertainment Restaurant Menu System

CS484 HCI, Fall 2026, MSA University · Phases II–IV

> **New here? Read [`START_HERE.md`](START_HERE.md).** Run `./start.sh` to start everything and `./check.sh` to see what's done.

A restaurant-table tablet where customers order by **touch** or by **hand gestures**; the project compares the two techniques. The screen adapts to its context:
- who is at the table (face ID or Bluetooth phone)
- the time of day
- the guest's **facial expression** and **gaze**
- the **objects on the table** (YOLO)
- **body and object actions** ($1)
- the stage of the restaurant **scenario**

A **Unity + Vuforia AR** app shows the dishes in 3D on the printed table card. Staff manage context-aware content live, and a built-in **experiment mode** records the user study that is analysed with **repeated-measures ANOVA**.

> **Every recognition model is trained by us on a dataset and evaluated on held-out data.** See `reports/phase4_technical.md`, with figures in `reports/figures/`.

## Phase IV rubric: where everything is

| # | Rubric item | Marks | Where | Result |
|---|---|---|---|---|
| 1 | CRUD content based on the context | 2 | staff.html → **Context content** (`web/staff_phase4.js`), `hub/db.py` `context_content`, `hub/adaptive.py`; customer CRUD in **My profile** | live on every tablet |
| 2 | Context-awareness service from the Scenario | 1 | `hub/scenario.py` (11 stages, logged); Context panel + staff **Scenario & study** | tested |
| 3 | Display AR object | 2 | `ar_unity/` (Unity 2021.3 + Vuforia 10.12, C# `TcpClient` on port 5000); fallback `web/ar.html` | see `ar_unity/README.md` |
| 4 | YOLO detection & tracking | 1 | `training/train_yolo.py` → `models/yolo_restaurant.pt`; `services/object_service.py` (ByteTrack) | mAP50 0.567 (10 classes) |
| 5 | $1 actions for objects and skeleton | 1 | `services/action_service.py` (Holistic joints as strokes), `object_service.py` (track trajectories), `$1`/`$N` gesture templates | 83.3 % skeleton (unseen people), 100 % drawn gestures (unseen users) |
| 6 | User ID by face identification | 1 | `training/train_face.py`, `services/face_service.py`, `tools/enroll_face.py` | 5 team members: 97.6 % identified, 0 % false accepts |
| 7 | Facial expression + adaptive UI | 1 | `training/train_emotion.py` → our CNN, `services/emotion_service.py`, rules in `hub/adaptive.py` | 71.8 % on FER-2013 PrivateTest |
| 8 | Gaze heatmap + adaptive UI | 2 | calibration `web/gaze.js` → `services/gaze_service.py` (per-user ridge / CNN), `tools/gaze_heatmap.py`, staff **Attention** | CNN 119 px / 2.3° (ridge 287 px / 5.5°) |
| 9 | Experiments with 5 users | 1 | tablet **Experiment mode** (`web/experiment.js`), `experiments/` (protocol, consent, script, checklist) | run by the team |
| 10 | Results with ANOVA | 2 | `analysis/analyze_experiments.py` → `reports/experiment_results.md` | pipeline tested |
| 11 | Heuristic evaluation | 1 | `reports/heuristic_evaluation.md` (+ fixes in code) | done |

The 10-minute demo for all 11 items is in `docs/demo_script.md`.

## Architecture

```
 camera_server ──frames, TCP :5051──► gesture · face · emotion · gaze · objects · actions   (one process each)
                                          │ JSON lines over TCP :5050  (common/protocol.py)
 bluetooth_service ─────────────────────► hub/hub.py ── SQLite data/restaurant.db
                                          context_engine + adaptive + scenario + experiments
                         WebSocket :8765 │                     │ TCP :5000
   tablet index.html · staff.html · game.html · ar.html        Unity AR app (C# TcpClient)
```

Only one process can open a webcam on Windows, so `services/camera_server.py` shares it. It uses Lab 4's threads and a `Lock`. Every service also runs on its own and then opens the camera directly.

## Setup (once)

You need Windows or macOS, **Python 3.11** (MediaPipe has no wheels for 3.13+), Chrome, and an NVIDIA GPU (optional, but it makes training fast).

```bash
py -3.11 -m venv .venv
.venv\Scripts\activate                     # macOS: source .venv/bin/activate
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124   # CPU-only: pip install torch torchvision
pip install -r requirements.txt
pip install --no-deps face_recognition git+https://github.com/ageitgey/face_recognition_models
```

The trained models are already in `models/` on the development laptop. They are not in git (too big), so copy that folder to teammates, or reproduce them with the **"Training the models"** commands below.

## Running it

```bash
python run_all.py --all            # hub + camera + gestures + face + emotion + gaze + YOLO + $1 actions + Bluetooth
python run_all.py --all --bt-sim   # Bluetooth replaced by typed commands
python run_all.py --face --emotion # choose services
python run_all.py --no-camera      # touch only
python run_all.py --all --headless # no OpenCV debug windows
```

| Page | Address |
|---|---|
| Tablet | http://localhost:8000. Use `?kiosk=1` on real tables (hides the demo panel). |
| Staff | http://localhost:8000/staff.html. Logins: `mona` / `1234` (supervisor), `admin` / `0000`. Pages: Orders · Menu · **Context content** · **Attention** · **Scenario & study** |
| Web AR | http://localhost:8000/ar.html. `?preview=1` shows it without a camera. |
| Unity AR | `ar_unity/README.md` |
| Phone game | the QR code on the Games screen |

The 🧠 **Context panel** (bottom right of the tablet) shows:
- the scenario stepper
- every sensor's status
- every context rule that fired, with the reason
- demo controls for time, user, beacon, presence, light, emotion, objects, actions and gaze dwell
- *Calibrate gaze* and *Experiment mode*

## Training the models

```bash
python -m training.download_datasets                     # FER-2013, LFW, $1, $N MMG, KTH, COCO annotations
python -m training.train_emotion                          # our CNN on FER-2013        (Colab: training/train_emotion.ipynb)
python -m tools.enroll_face --name <Name>                 # each team member, then:
python -m training.train_face --purge-photos              # encodings + SVM + unknown threshold
python -m training.train_dollar_gestures                  # $1 + $N MMG -> templates for the drawn gestures
python -m tools.record_har --label wave --person <name>   # optional own clips, then:
python -m training.train_har_skeleton                     # KTH + own clips -> skeleton $1 templates
python -m training.train_object_actions                   # object-trajectory $1 templates
python -m tools.make_table_card                           # table card = AR target + AR.js marker + YOLO class
python -m training.prepare_yolo_dataset --train 2000 --val 400 --synthetic 600
python -m training.train_yolo                             # YOLO11 fine-tuned (Colab: training/train_yolo.ipynb)
```

Gaze is trained **per person on the tablet**: Context panel → *Calibrate gaze*. The error in pixels and degrees is shown at the end.

## The user study and analysis

See `experiments/README.md`. In short: Context panel → **Experiment mode** → consent, participant ID, counterbalanced conditions → 4 tasks per condition → SUS, UES-SF and satisfaction on the tablet. Then:

```bash
python -m tools.export_experiments          # SQLite -> experiments/data/*.csv
python -m analysis.analyze_experiments      # RM-ANOVA -> reports/experiment_results.md + figures
python -m tools.gaze_heatmap --by-condition # heatmaps per condition / participant
```

## Tests

```bash
python -m unittest tests.test_hub_phase4    # content CRUD, matching, adaptive rules, scenario, experiments (12 tests)
python -m hub.hub  &  python -m tests.smoke_live    # every socket: tablet, staff CRUD, sensors, Unity AR port
python -m tools.capture_screens             # screenshots of every screen (headless Chrome) -> reports/screenshots
```

---

## Phase II features (still there)

### Gestures (MediaPipe hands + DollarPy)
| Gesture | Action |
|---|---|
| ✋ Open palm held for about 0.6 s | Turn hand control on |
| Move your hand | Move the cursor (index knuckle) |
| 🤏 Quick pinch | Click whatever is under the cursor |
| Pinch + swipe left / right | Next / previous category |
| Pinch + swipe up / down | Scroll |
| Pinch + ⭕ circle | Open "My order" |
| Pinch + ✔ check | Add the open dish / place the order |
| Pinch + ❌ X | Back / cancel |
| Pinch + 🔺 triangle | Call staff |

Templates come from three places:
- `templates/default_templates.json` (generated by `tools/make_templates.py`)
- `templates/recorded_templates.json` (`python -m tools.record_templates`)
- **Phase IV:** `templates/dollar_dataset_templates.json` (from the public $1 / $N datasets)

### Context rules
Phase II: time of day → meal menu; Bluetooth user → greeting, language, diet, kids theme, favourites; presence (pose); hand; lighting; hand distance; restaurant beacon → games.

Phase IV adds: face ID; emotion; gaze; YOLO objects; $1 actions; scenario stage; and staff-managed content that combines any of these (see the technical report).

### Register your own phone (Bluetooth)
Run `python -m services.bluetooth_service --list`. Then either use **Sign in with your phone → Register this phone** on the tablet, or put the MAC address in `data/users.json` and delete `data/restaurant.db`. Modern phones randomise their BLE address, so keep the Bluetooth settings screen open, or use `--bt-sim`.

## Files

```
run_all.py                    start everything (flags per service)
config.json                   ports, thresholds, per-service settings
common/                       protocol (JSON lines), shared camera frames, fast dollarpy
hub/                          hub.py (+ hub_phase4.py), db.py, context_engine.py, adaptive.py, scenario.py, websocket.py
services/                     camera_server, gesture, face, emotion, gaze, object, action, bluetooth (+ model code)
training/                     dataset download/prep, every training script, Colab notebooks, metrics helpers
tools/                        enrol faces, record clips/trajectories, table card, heatmaps, export, screenshots, simulator
analysis/analyze_experiments.py   repeated-measures ANOVA
web/                          tablet (app.js, gaze.js, experiment.js), staff (staff.js, staff_phase4.js), game, AR
ar_unity/                     Unity + Vuforia scripts, target image, setup guide
experiments/                  study protocol, consent, facilitator script, checklist (+ data, gaze CSVs)
reports/                      phase4_technical.md, heuristic_evaluation.md, figures/, metrics/, screenshots/
datasets/README.md            dataset sources and licences (data itself not in git)
models/                       trained weights (not in git)
```
