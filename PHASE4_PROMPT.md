# Prompt for Claude Code — CS484 HCI Project, Phase III / IV

Paste everything below this line into Claude Code, opened inside the project folder.

---

You are continuing a university HCI team project. The Phase II code is already in this folder and works. Your job is Phase III/IV: extend it (do NOT start over), train every recognition model ourselves on datasets, and follow the methods the course labs teach. Work in small, tested steps and keep everything runnable.

## 0. Before writing code

1. Read `README.md`, `Phase2 Summary and How to Run.txt`, and skim `hub/`, `services/`, `web/`, `tools/` so you understand the existing system.
2. Read every lab file in `labs/` (the user will copy the course lab notebooks, slides and files there — see section 2).
3. Ask me these, then wait for answers:
   - OS (Windows/macOS) and whether the laptop has an NVIDIA GPU (decides local vs Google Colab training).
   - Is Unity 2021.3.x + Vuforia installed? (needed for the AR item, like Lab 9).
   - Is there a separate Phase III rubric? If yes, I will paste it.
   - The team members' names (for face-ID enrolment folders).
4. Then write a short plan (one line per rubric item: method, dataset, files) and wait for my "go".

## 1. The existing project (Phase II, already done)

"OLIVE / TABLE — Interactive Entertainment Restaurant Menu System". A table tablet where customers order food by touch or hand gestures.

- `hub/hub.py` — central server: TCP :5050 (Python modules send JSON lines), WebSocket :8765 (hand-written on raw sockets, `hub/websocket.py`), HTTP :8000 serves `web/`.
- `hub/db.py` — SQLite `data/restaurant.db` (users, categories, items, orders, points_ledger, rewards, redemptions, game_sessions, staff, assist, audit). Seeded from `data/menu.json` + `data/users.json`.
- `hub/context_engine.py` — context rules (time of day → meal period, user profile → language/diet/child/favourites, presence, hand, lighting, hand distance, Bluetooth beacon → games). Returns `rules_fired` shown in the UI's Context panel.
- `services/tracker.py` (MediaPipe hands+pose, both Tasks and legacy APIs), `services/gesture_service.py` (cursor, pinch click, pinch-and-draw strokes), `services/gesture_recognizer.py` (DollarPy $P with templates in `templates/`), `services/bluetooth_service.py` (PyBluez/bleak, `--simulate`).
- `web/index.html|app.js|style.css` (tablet, built from the team's Figma file: colours #173e32 forest, #a54c35 terracotta, #f7f4ed canvas, fonts Lora + Inter), `web/staff.html|staff.js` (staff dashboard), `web/game.html` (phone game via QR).
- `tools/` — make_templates, record_templates, simulator, analyze_survey.
- Figma file: https://www.figma.com/design/YLbjmhkQVvD9lEpkh5qmVf/HCI-Project — keep new screens in the same design language.

Keep the architecture: every new sensor/model = a new service process that talks to the hub over the TCP JSON-lines protocol (`common/protocol.py` `HubClient`). Use threads like Lab 4 (camera loop in one thread, socket in another).

## 2. What the course labs teach (follow these methods — the grader expects them)

| Lab | Topic | Method used in the lab |
|---|---|---|
| 2 | Usability rules + Figma | Navigation, Familiarity, Consistency, Error prevention, Feedback, Visual clarity, Flexibility & efficiency |
| 3 | Surveys + location awareness | Bluetooth with `pybluez2` (`discover_devices`) and `bleak` (`BleakScanner.discover`) |
| 4 | Sockets + threading | Python `socket` server/client, `pickle`, `threading` + `Lock`; a **C# TcpClient** client (`CSharpClient`) reading from a Python server on port 5000 — this is how Python talks to Unity |
| 5 | HAR (MediaPipe + $1) | MediaPipe **Holistic**; `dollarpy` `Template`/`Recognizer`/`Point(x, y, stroke_id)`; skeleton joints (shoulders, elbows, wrists, pinky, index, hips = pose landmarks 11–24) each as its own stroke id; templates recorded from **videos per class** (dataset folders), 2 samples per class to train, 1 to test |
| 6 | Face detection, recognition, expressions | OpenCV **Haar cascade** (`haarcascade_frontalface_default.xml`) for detection; `face_recognition` encodings from photos in a `people/` folder (`addPerson(path, name)`), webcam loop at 1/4 resolution; `DeepFace.analyze(..., actions=["emotion", ...])` |
| 7 | Facial landmarks, gaze, heatmaps | dlib/OpenCV landmarks; webcam gaze tracking following https://github.com/sho-87/webcam-eye-tracker (collects calibration data and trains a model); heatmap from gaze (x, y) points — `labs/data-6.csv` is an example: ~49k rows of `x, y` screen coordinates |
| 8 | YOLO | Ultralytics **YOLO11** (`YOLO("yolo11n.pt")`, `model.predict`), COCO classes; **"Train your own model"** with the YOLO training pipeline and **Roboflow** datasets; also YOLOv7 on Colab |
| 9 | Unity + AR | Unity 2021.3.5f1, **Vuforia 10.12.3**: Target Manager database → AR Camera → Image Target → 3D object. The lab package `HCI_1.unitypackage` has image targets `8q9pe` (gravel photo) and `b`; `14-girl-obj.rar` is an example OBJ model |

The project's overall goal (every lab slide): **compare 2 different interaction techniques and evaluate them on user satisfaction, engagement, usability, and surveys.** For us: **touch vs. hand-gesture** ordering (optionally a third: gaze-assisted).

## 3. Phase IV rubric (15 marks) — build every item

| # | Item | Marks |
|---|---|---|
| 1 | CRUD content based on the context | 2 |
| 2 | Applying context awareness service from the Scenario | 1 |
| 3 | Display AR object | 2 |
| 4 | Object detection & tracking using YOLO | 1 |
| 5 | Action recognition using $1 for both objects and skeleton | 1 |
| 6 | Capture user ID using face identification | 1 |
| 7 | Facial expression monitoring + adaptive interface based on the current emotion | 1 |
| 8 | Gaze tracking heatmap + adaptive interface | 2 |
| 9 | Record experiments for 5 users | 1 |
| 10 | Write the experiment results using ANOVA | 2 |
| 11 | Heuristic evaluation of our app | 1 |

## 4. Hard rule: TRAIN the models ourselves

The instructor requires that we train the models, not just use pretrained ones. For each model: download/collect the dataset, write a training script or Colab notebook, save the weights in `models/`, report accuracy (train/val split, confusion matrix, metrics plot saved to `reports/figures/`), and load OUR weights in the live service. Where a pretrained backbone is used as a starting point (YOLO), say so honestly and still train on our dataset. Never present a pretrained model as our own.

Heavy training (YOLO, emotion CNN) → produce a Google Colab notebook in `training/` that mounts Drive, downloads the dataset, trains on GPU, and exports the weights; I'll run it and put the weights in `models/`. Light training runs locally.

## 5. How to build each item

### 1. CRUD content based on the context (2)
- New table `context_content` (id, title, body, image/AR model, target item ids, conditions JSON: meal_period, emotion, user/age_group/diet, gaze_interest, presence, beacon, weekday, start/end dates; priority; active) plus `context_rules` if useful.
- Staff dashboard page "Context content": full Create / Read / Update / Delete with validation and audit log, preview of "who will see this".
- The context engine selects matching content each recompute and the tablet shows it (banners, recommendations, offers, AR model choice). Changing a row updates every tablet live (existing hub broadcast).
- Customers' own CRUD too where it makes sense (profile preferences, favourites, saved orders).

### 2. Context awareness service from the Scenario (1)
- A `services/context_service.py` (or extend the hub) that implements the report's Scenario step by step: arrival (face/Bluetooth) → greeting → menu by time → emotion/gaze adaptation → order → staff completion → points → games. Log each context transition with timestamps (also feeds the experiments). Show the scenario state in the Context panel.

### 3. Display AR object (2)
- Follow Lab 9: Unity 2021.3.x + Vuforia, Image Target on a printed **table card / menu card** (make our own target image in the OLIVE / TABLE style; you may reuse the lab's `8q9pe` target for testing).
- 3D food models (burger, juice, etc.) from free sources (Sketchfab / Poly Pizza, CC licence; record the licence in `ASSETS_LICENSES.md`).
- Unity connects to the hub with a **C# TcpClient** (Lab 4 CSharpClient pattern) on a dedicated port; when the customer opens a dish on the tablet (or the context service recommends one), the hub sends `{"type":"ar_show","item_id":...}` and Unity shows that dish's 3D model on the target, with name and price. Also show AR emotion/gaze-driven suggestions.
- Put the Unity project in `ar_unity/` with a README of exact setup steps (licence key, database import). If Unity isn't installed, also provide a fallback web AR view (three.js over the camera) — but Unity+Vuforia is the primary deliverable.

### 4. YOLO object detection & tracking (1) — TRAINED
- Ultralytics YOLO11 (Lab 8). Train on a restaurant dataset: start from a Roboflow Universe food/tableware dataset (find a suitable one, record its URL + licence) and ADD our own photos of the real items we demo (cup, plate, menu card, phone, the AR card), labelled in Roboflow. Classes ~5–10.
- Colab notebook `training/train_yolo.ipynb`: download dataset (Roboflow API), train (`model.train(data=..., epochs=..., imgsz=640)`), show mAP/PR curves, export `models/yolo_restaurant.pt`.
- `services/object_service.py`: webcam + `model.track(..., persist=True)` (ByteTrack) → sends tracked objects (id, class, box, centre) to the hub at ~10 Hz. Context uses it (e.g., cup removed/empty → suggest a drink refill; phone on table → offer games; plate present → order served).

### 5. $1 action recognition for objects AND skeleton (1)
- Use `dollarpy` exactly like Lab 5.
- **Skeleton:** record short videos per action class into `datasets/har/<class>/` (e.g., wave = call waiter, raise hand, thumbs-up, swipe arm) with MediaPipe Holistic joints as separate stroke ids, like the lab's getPoints(). Tool to record webcam clips. Train = build templates from training clips; evaluate on held-out clips (≥ 2 train / 1 test per class per person; report accuracy and a confusion matrix).
- **Objects:** the YOLO-tracked object's centre trajectory (e.g., the menu card or a cup moved in a circle / shaken / lifted) → `Point`s → `dollarpy` templates, same train/test protocol.
- Also convert the public **$1 Unistroke** and **$N MMG** gesture datasets (University of Washington ACE Lab) into templates for the drawn hand gestures (circle, check, X, triangle) and merge with our recordings.
- Live: both recognisers run in services and send `{"type":"action","source":"skeleton|object","name":...,"score":...}`; map actions to UI commands.

### 6. Face identification for user ID (1) — TRAINED
- Lab 6 method: Haar cascade (or face_recognition's detector) for detection.
- Enrolment tool `tools/enroll_face.py`: captures 30–50 webcam images per team member into `datasets/faces/<name>/` (varied angles/lighting). Add an "unknown" class from LFW (Labeled Faces in the Wild) samples.
- Train a classifier on our dataset (e.g., `face_recognition` 128-d encodings + SVM/KNN, and/or OpenCV LBPH); report accuracy on a held-out split and an unknown-rejection threshold.
- `services/face_service.py` sends `{"type":"face_id","user_id":...,"confidence":...}`; the hub links faces to user accounts (new column in users), used alongside Bluetooth; register a face from the tablet sign-in sheet. Privacy: store encodings, not raw photos, after training; explain in the UI.

### 7. Facial expression + adaptive interface (1) — TRAINED
- Dataset: **FER-2013** (Kaggle). Train our own CNN (Keras/PyTorch) on 48×48 grayscale, 7 emotions; Colab notebook `training/train_emotion.ipynb`; report accuracy + confusion matrix; export `models/emotion_cnn.*`. (DeepFace from Lab 6 may be used ONLY as a comparison baseline in the report.)
- `services/emotion_service.py`: Haar face → crop → our CNN → smoothed emotion over ~2 s → hub.
- Adaptive UI rules (in the context engine, shown in Context panel): angry/frustrated/sad repeated → simplify screen, enlarge targets, offer "Need help? Call staff", suggest switching to touch; confused/neutral long dwell → show help tip; happy → suggest dessert/games/rewards; surprise on price → show cheaper alternatives. Log emotions per task for the experiments.

### 8. Gaze tracking heatmap + adaptive interface (2) — TRAINED
- Follow Lab 7 / sho-87 webcam-eye-tracker: a calibration screen on the tablet (dots the user looks at) collects eye-crop images (MediaPipe Face Mesh iris landmarks or dlib) + screen coordinates; train a small CNN/regressor per user (or a general one on all collected data); report error in pixels/degrees.
- `services/gaze_service.py` streams gaze (x, y) to the hub → tablet; store every session's gaze points as CSV in the same `x, y` format as `labs/data-6.csv`.
- Heatmaps: `tools/gaze_heatmap.py` renders a heatmap over a screenshot of the menu (Gaussian kernel, colour map) per user and per condition; staff dashboard page shows aggregated heatmaps of which dishes get attention.
- Adaptive UI: dwell on a dish card > ~1.5 s → highlight it and show details/AR suggestion; dishes with high attention move up; areas never looked at (e.g., a missed button) get emphasis; "looking away" pauses timers.

### 9. Record experiments for 5 users (1)
- Within-subjects study: each of 5 participants does the same ordering tasks with **Touch** and **Hand gestures** (and optionally **Gaze-assisted**), order counterbalanced.
- Build `experiments/` mode in the tablet: participant ID, condition, task script ("Order a House burger and an orange juice", "Find a vegetarian dish under EGP 100"...), automatic logging to SQLite/CSV of: task completion time, errors/wrong selections, recognition failures, number of actions, emotion timeline, gaze points, plus post-task questionnaires (SUS for usability, a short engagement scale e.g. UES-SF, satisfaction 1–7) entered on the tablet.
- Also: consent form text, a facilitator script, and a checklist. **Do not invent any participant data** — the team runs the 5 real sessions.

### 10. Results with ANOVA (2)
- `analysis/analyze_experiments.py` (or notebook): load logs → descriptive stats → **one-way repeated-measures ANOVA** per measure (time, errors, SUS, engagement, satisfaction) across conditions (statsmodels `AnovaRM`), check assumptions (normality Shapiro-Wilk, sphericity / Greenhouse-Geisser when 3 conditions), effect size (partial η²), post-hoc paired t-tests with Bonferroni; box plots and bar charts with error bars; write an APA-style results paragraph per measure, e.g. "F(1, 4) = …, p = …, η²p = …". Note the small-sample limitation (n = 5).
- Test the pipeline with a clearly labelled SYNTHETIC file only, then delete it; the report uses only real data.

### 11. Heuristic evaluation (1)
- `reports/heuristic_evaluation.md`: evaluate our app with Nielsen's 10 heuristics AND the Lab 2 usability rules (navigation, familiarity, consistency, error prevention, feedback, visual clarity, flexibility & efficiency). For each: evidence from our screens (take screenshots), problems found, severity 0–4, fix. Fix the severe ones in the code.

## 6. Datasets to download (record source + licence in `datasets/README.md`)

| Use | Dataset |
|---|---|
| Emotion CNN | FER-2013 (Kaggle) |
| YOLO | A Roboflow Universe food/tableware dataset + our own labelled photos |
| $1 drawn gestures | $1 Unistroke and $N MMG datasets (UW ACE Lab) |
| Face ID | Our own enrolment photos + LFW for the "unknown" class |
| Gaze | Our own calibration recordings (sho-87 method) |
| Skeleton actions | Our own recorded videos per class (Lab 5 method) |
| AR | Free CC-licensed 3D food models |

Do not commit large datasets or weights to git (`.gitignore`); provide download scripts.

## 7. Deliverables and quality bar

- Everything starts with one command (extend `run_all.py` with flags for each new service) and degrades gracefully if a camera/model/Unity is missing.
- Each new service prints what it detects and has a debug window like the existing gesture preview.
- Update `README.md` and write `reports/phase4_technical.md` with, per rubric item: method, dataset, training setup, metrics (with figures), how it adapts the UI, and how to demo it.
- A demo script that shows all 11 items in about 10 minutes.
- Test each step before moving on; show me results (accuracy numbers, screenshots) as you go.
- Ask before deleting or rewriting existing Phase II code.
