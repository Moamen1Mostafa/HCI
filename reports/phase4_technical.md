# OLIVE / TABLE — Phase IV technical report

CS484 Human–Computer Interaction, Fall 2026 · MSA University

The project compares two **interaction techniques for ordering at a restaurant table: touch vs. hand gestures**. Gaze-assisted ordering is an optional third condition. Phase II built the tablet, the hub, MediaPipe and DollarPy gestures, and Bluetooth user ID. Phase IV adds context-aware content, AR, YOLO, $1 actions on skeleton and objects, face ID, emotion, gaze, the user study and its analysis.

**Every recognition model below was trained by us on a dataset, and its accuracy was measured on held-out data.** Weights are in `models/`, figures in `reports/figures/`, raw numbers in `reports/metrics/*.json`. The one pretrained starting point, the YOLO11 backbone, is stated as such.

| # | Rubric item (marks) | Method | Data | Result on held-out data |
|---|---|---|---|---|
| 1 | CRUD content based on context (2) | `context_content` table, staff CRUD page with validation, audit log and preview; customer CRUD for profile, favourites, saved orders and face | — | live on every tablet, tested |
| 2 | Context-awareness service from the Scenario (1) | `hub/scenario.py` state machine, 11 stages, logged with timestamps | — | tested end to end |
| 3 | Display AR object (2) | Unity 2021.3 + Vuforia 10.12 image target (table card) ← C# `TcpClient` ← hub port 5000; web AR.js fallback | our table card, procedural 3D dishes | socket tested |
| 4 | YOLO detection & tracking (1) | **YOLO11s fine-tuned** + ByteTrack | COCO-2017 restaurant subset (9 classes) + our synthetic table-card class | mAP50 **0.567**, mAP50-95 0.428 |
| 5 | $1 for objects and skeleton (1) | dollarpy ($P). Skeleton: Holistic joints as strokes (Lab 5). Objects: YOLO track trajectories. Drawn gestures: $1/$N datasets | KTH actions; $1 Unistroke + $N MMG | skeleton **83.3 %** (unseen people), drawn gestures **100 %** (unseen users), object trajectories 100 % |
| 6 | Face identification (1) | Haar → `face_recognition` 128-d encoding → **our SVM + rejection threshold** | our 5 team members (205 photos) + LFW strangers | known correct **97.6 %**, strangers accepted **0 %** |
| 7 | Facial expression + adaptive UI (1) | **our CNN trained from scratch** | FER-2013 | **71.8 %** on PrivateTest |
| 8 | Gaze heatmap + adaptive UI (2) | calibration → **per-user ridge / CNN regressor** (sho-87 method) → dwell, heatmaps | own calibration recordings | CNN **119 px / 2.3°** (ridge 287 px / 5.5°) on held-out points |
| 9 | Record experiments, 5 users (1) | Experiment mode: counterbalanced tasks, automatic logging, SUS / UES-SF / satisfaction | real sessions (to be run) | pipeline tested |
| 10 | Results with ANOVA (2) | `analysis/analyze_experiments.py`: RM-ANOVA, Shapiro, Mauchly/GG, η²p, Bonferroni | experiment logs | pipeline tested on synthetic data (deleted) |
| 11 | Heuristic evaluation (1) | Nielsen's 10 heuristics + the Lab 2 usability rules | 25 screenshots | `reports/heuristic_evaluation.md` |

---

## System architecture

```
 camera_server ──JPEG frames TCP :5051──► gesture · face · emotion · gaze · objects · actions services
                                                    │ JSON lines, TCP :5050 (common/protocol.py)
                                                    ▼
 bluetooth_service ───────────────────────────►  hub/hub.py  ── SQLite (data/restaurant.db)
                                               context_engine + adaptive + scenario
                                     WebSocket :8765 │                  │ TCP :5000 (JSON lines)
                          tablet (index.html) · staff.html · game.html · ar.html     Unity AR app (C# TcpClient)
```

- Windows lets only one process open a webcam, so `services/camera_server.py` owns the camera and streams frames to every vision service. It follows the Lab 4 pattern: one thread captures frames behind a `Lock`, and each client gets its own sender thread. A service started on its own falls back to opening the camera directly (`common/frames.py`).
- Every new sensor or model is its own process talking to the hub with the Phase II JSON-lines protocol. The shared `HubClient` sends a heartbeat every 4 s so the Context panel shows every service's status.
- A client that stops reading (a frozen tab, for example) is dropped after a 3 s send timeout instead of blocking the hub (`hub/websocket.py`). We found this problem while testing.

---

## 1 · CRUD content based on the context (2 marks)

**Staff CRUD.** The `context_content` table (`hub/db.py`) has these columns: title, body, kind (banner / offer / recommendation / tip / AR), dishes, AR model, conditions JSON, priority, active, start and end date, plus who and when. The conditions can be any combination of:

| Condition | Sensed by |
|---|---|
| `meal_period` | clock |
| `emotion` | our CNN |
| `user_ids`, `age_group`, `diet`, `language`, `identified` | face ID / Bluetooth profile |
| `gaze_interest` | gaze dwell |
| `presence` | camera |
| `beacon` | Bluetooth beacon |
| `weekday` | clock |
| `objects_present`, `objects_absent` | YOLO |
| `scenario_stage` | scenario service |
| `action` | $1 actions |

`staff.html` → **Context content** (screenshot `reports/screenshots/21_staff_context_content.png`) gives full **create / read / update / delete**:
- Validation runs both in the browser and in the hub. It catches an empty title, unknown dishes, an offer without dishes, an end date before the start date, and unknown condition keys.
- Every change is written to the **audit log** shown next to the form.
- Deleting asks for confirmation and offers **Undo**. The active switch pauses a row without deleting it.
- **"Who will see this"** is a live preview. It lists which known customers (and guests) match the person conditions, describes the situational conditions in words, and says whether the row would show on Table 08 right now.

**Selection.** `hub/adaptive.py: select_content()` runs on every context recompute and returns the matching rows ordered by priority, with the reason they matched. Rows whose dishes aren't allowed for this guest (for example meat for a vegetarian, or caffeine for a child) are dropped. The tablet then shows them:
- **banners and tips** at the top
- **offers** with an "Add both · EGP …" button
- **recommendations** with a "Recommended now" chip on the dish cards
- **AR suggestions** with a "View in AR" button

Because a staff change triggers `recompute(force=True)`, every tablet updates instantly. `tests/smoke_live.py` checks this: create → visible on the tablet, update → updated, delete → gone.

**Customer CRUD.** Under *My profile* (`12_profile_crud.png`) a customer can:
- read and update their preferences (name, language, vegetarian, child)
- add and remove favourites (the ♡ on each dish)
- create, read, rename and delete saved orders, and add one to the cart in one tap
- register their face (only encodings are stored)
- delete the account and face data

There are 12 seed rows (`data/context_content.json`), and each one demonstrates a different sensor.

## 2 · Context-awareness service from the Scenario (1 mark)

`hub/scenario.py` implements the Scenario as a state machine. Each step, and what moves the table into it:

| # | Stage | Triggered by |
|---|---|---|
| 1 | idle | — |
| 2 | arrived | camera person or face |
| 3 | identified | face ID, Bluetooth phone, or "continue as guest" |
| 4 | greeted | personal greeting, language, diet, kids theme |
| 5 | browsing | menu for the time of day; emotion and gaze adapt it |
| 6 | ordered | order sent |
| 7 | preparing | staff |
| 8 | served | staff mark it ready, or YOLO sees a bowl, sandwich or cake on the table |
| 9 | completed | points posted |
| 10 | playing | phone game started (beacon proves the guest is inside) |
| 11 | left | absence → session reset for privacy |

Every transition is stored in `scenario_log` with a timestamp, the cause and a session id (for example `identified (face: Omar)`). It is shown as a stepper with history in the tablet's Context panel (`09_context_panel.png`) and on the staff **Scenario & study** page (`23_staff_scenario_study.png`). The scenario stage is itself a context condition, so content can target "served" or "ordered" guests. Unit test: `tests/test_hub_phase4.py::ScenarioFlow`.

## 3 · Display AR object (2 marks)

**Primary: Unity 2021.3 + Vuforia 10.12 (Lab 9).** The project is in `ar_unity/`, with exact steps in `ar_unity/README.md`.
- **Image target:** our printed **OLIVE / TABLE table card** (`ar_unity/TargetImages/olive_table_card.jpg`, made by `tools/make_table_card.py`). Its photo-rich top half gives Vuforia many features.
- **Socket (Lab 4):** `HubClient.cs` is a **C# `TcpClient`**, the lab's `CSharpClient` pattern. A background thread reads JSON lines from the hub's AR server on **port 5000**, and a `ConcurrentQueue` hands messages to Unity's main thread.
- **Display:** `ARMenuController.cs` shows the requested dish on the card, spinning, with its name, price and the reason ("You looked at it", "A treat for a happy table").
- **Models:** `FoodModelFactory.cs` builds stylised dishes (burger, juice, fries, ice cream, cake, coffee, bowl, salad, chicken, pancakes) from primitives, so the scene works without imported assets. Real CC0 models can be dropped into the prefab list (`ASSETS_LICENSES.md`).
- **Setup:** `Editor/OliveSceneBuilder.cs` adds the menu item **OLIVE → Set up AR scene**, which does the Lab 9 steps (AR Camera, Image Target, OLIVE objects) in one click.

**What triggers AR.**
- Opening a dish on the tablet, or tapping **View in AR**.
- A gaze dwell on a dish, through the AR content row.
- Lifting the menu card (a $1 object action).
- The hub sends `{"type":"ar_show","item_id":"m1","name":"House burger","price":280,"model":"burger","why":"…","emotion":"happy"}`. Each dish's AR model is a column in `items`, set from the staff page.

**Fallback:** `web/ar.html` uses A-Frame + **AR.js** with a pattern marker (`web/ar/olive_marker.patt`, generated by us) printed on the same card. It receives the same `ar_show` items over the WebSocket. `ar.html?preview=1` shows the 3D dish without a camera (`25_web_ar_preview.png`).

**Tested:** `tests/smoke_live.py` connects as the Unity side on port 5000 and receives the `ar_show` message. The Unity scene itself needs Unity and a Vuforia licence key, which aren't installed on this laptop yet (see the README).

## 4 · Object detection & tracking with YOLO (1 mark) — trained

- **Model:** Ultralytics **YOLO11s**. *Honest note:* we start from the COCO-pretrained `yolo11s.pt` backbone (transfer learning, as in Lab 8) and fine-tune **all layers** on our own 10-class dataset.
- **Dataset** (`training/prepare_yolo_dataset.py`), 2,436 train and 520 val images, 10 classes:
  - Restaurant table-top objects from **COCO 2017**: cup, bottle, fork, knife, spoon, bowl, cell phone, sandwich, cake. We kept images that contain them and preferred ones with a dining table, giving 1,836 train / 400 val images, with balanced classes and boxes converted to YOLO format.
  - **Our own class "menu card":** the table card composited onto restaurant photos with random perspective, scale, rotation, lighting, blur, occlusion and noise (`training/synthetic_cards.py`), 600 images.
  - The prompt suggested Roboflow, but downloading needs an API key. `training/train_yolo.ipynb` has a ready Roboflow cell, and `prepare_yolo_dataset.py --own` merges photos labelled in Roboflow or labelImg.
  - The validation images come from COCO **val2017**, which the pretrained weights never trained on.
- **Training:** 60 epochs, 640 px, batch 16, cosine LR, RTX 4060 (about 35 min). Script `training/train_yolo.py`; Colab notebook `training/train_yolo.ipynb`.
- **Results on the validation set:**

| Class | mAP50 | mAP50-95 |
|---|---|---|
| cup | 0.639 | 0.490 |
| bottle | 0.584 | 0.411 |
| bowl | 0.584 | 0.432 |
| fork | 0.562 | 0.385 |
| sandwich | 0.493 | 0.344 |
| cell phone | 0.486 | 0.336 |
| cake | 0.486 | 0.337 |
| knife | 0.458 | 0.301 |
| spoon | 0.377 | 0.246 |
| menu card (synthetic) | 1.000 | 0.995 |
| **all** | **0.567** | **0.428** (P 0.713, R 0.523) |

  COCO validation photos are cluttered, and cutlery is small and thin, which is why spoon and knife score lowest. The menu-card score is optimistic because train and val are both synthetic composites. Before the demo, add 30–50 real photos of the printed card (`--own`) and retrain.
- **Figures:** `yolo_training_curves.png`, `yolo_pr_curve.svg`, `yolo_confusion.svg`, `yolo_val_batch0_pred.jpg`.
- **Live** (`services/object_service.py`):
  - `model.track(frame, persist=True, tracker="bytetrack.yaml")` at about 10 Hz.
  - Each object (track id, class, box, centre) goes to the hub, and a debug window draws boxes and trajectories.
  - **Context use:** a cup on the table after serving → "Another drink?"; a phone on the table while waiting → "Play while you wait"; a bowl, sandwich or cake → scenario stage *served*.

## 5 · Action recognition using $1 for objects and skeleton (1 mark)

All three recognisers use **dollarpy** exactly as in Lab 5 (`Template`, `Recognizer`, `Point(x, y, stroke_id)`). dollarpy re-normalises every template on every call, which is slow for long templates. `common/dollar.py` therefore normalises each template once. The algorithm and results are unchanged; it just runs about twice as fast.

**a) Skeleton actions** (`training/train_har_skeleton.py`, `services/action_service.py`)
- **Features (Lab 5 `getPoints()`):** MediaPipe **Holistic** pose landmarks for shoulders, elbows, wrists, pinky, index and hips (11–20, 23, 24). Each joint's trajectory is **its own stroke id**.
- **Dataset:** **KTH Human Actions** (Schuldt et al., 2004), 25 people × 4 scenarios. *handwaving → wave* (call a waiter), *handclapping → clap* (open the games), *boxing → push* (back / dismiss). Our own clips recorded with `tools/record_har.py` (`datasets/har/<class>/<person>_<n>.mp4`) are merged automatically.
- **Protocol (Lab 5: 2 samples per class to train, the rest to test), person-independent:** people 1–16 give 2 clips per class as templates (96 templates); people 17–25 are never seen, and all 108 of their clips are test samples. Each clip is a 2-second window.
- **Result:** accuracy **0.833**, macro-F1 0.831 (wave 0.82, clap 0.88, push 0.79). Figure: `har_skeleton_confusion.png`.
- **Live:** a sliding 2 s window every 0.5 s. A motion-energy gate (the hands must move) rejects "no action", and the same label must win twice in a row.

**b) Object actions** (`training/train_object_actions.py`, inside `object_service.py`)
- **Input:** the **centre trajectory of a YOLO-tracked object**. When the object stops moving, the path is classified with $1.
- **Actions:** *circle* (cup → refill suggestion), *shake* (cup or phone → call staff), *lift* (menu card → show the featured dish in AR). $P ignores direction, so "lift" is confirmed from the start and end points.
- **Templates and tests:**
  - "circle" comes from the **$1 dataset** circles: 7 users train, 3 different users test.
  - "shake" and "lift" are **generated** parametric trajectories, with different random seeds for train and test. We say so plainly.
  - Real trajectories recorded with `tools/record_object_actions.py` are split half and half between train and test.
- **Result:** 34 templates, 90 test trajectories, accuracy 1.000. This is easy because the shapes are very distinct. Record real trajectories to make the test meaningful.

**c) Drawn hand gestures** (Phase II gestures, upgraded)
- **Datasets:** the public **$1 Unistroke** (Wobbrock et al., 2007; circle, check, x, triangle) and **$N MMG** (Anthony & Wobbrock, 2012; X, line → swipe) datasets from the UW ACE Lab, converted to templates (`training/train_dollar_gestures.py`).
- **Protocol:** user-independent. 7 of 10 $1 users and 14 of 20 MMG users give 2 medium-speed samples per class; the other users are the test set (270 gestures).

| Template set | Accuracy | Speed |
|---|---|---|
| Phase II generated templates | 0.963 | — |
| Dataset templates | **1.000** | — |
| Merged live set (59 templates) | **1.000** | 0.2 s per gesture |

  Figures: `dollar_gestures_confusion*.png`.

Every recognised action is sent as `{"type":"action","source":"skeleton|object","name":…,"score":…}` and mapped to UI commands: wave → staff alert on the staff dashboard plus a banner, clap → Games, push → Back.

## 6 · Capture user ID using face identification (1 mark) — trained

- **Detection:** Lab 6 **Haar cascade** on a ¼-size frame, as in the lab's webcam loop.
- **Encoding:** `face_recognition` 128-number encoding.
- **Our classifier** (`training/train_face.py`): a linear **SVM** says who it is, and a **nearest-encoding distance threshold** rejects strangers. The threshold is tuned on a validation split to maximise balanced accuracy (known accepted and correct vs. strangers rejected).
- **Data:**
  - Team members enrol with `tools/enroll_face.py --name <Name>`, which takes 40 photos with prompts to turn the head, come closer, smile and so on.
  - Strangers come from **LFW** (Labeled Faces in the Wild). They are split by person, half for threshold tuning and half for testing.
  - **Our team:** 5 members (Ashraf, Eyad, Marslino, Moamen, Nadeem), 40–45 photos each, 205 photos in total.
- **Data cleaning:** before the final training, we grouped all enrolment photos by face similarity (agglomerative clustering on the encodings). This showed that 52 photos in two members' folders actually showed a third member, who had been in front of the camera during their enrolment. The confusion matrix showed the same thing: one member was recognised only 43 % of the time. After the misfiled photos were removed, every folder contained one person.
- **Split:** known faces 60 / 20 / 20 % train / val / test.
- **Result (final model, 5 team members):** threshold 0.39.
  - **97.6 %** of known test faces identified correctly (40 of 41); the one miss was rejected as "unknown", never given the wrong name
  - **0 %** of 300 stranger faces accepted (false-accept rate)
  - closed-set SVM accuracy 100 %
  - overall 99.7 % on 341 test faces, macro-F1 0.989
  - Per person (test recall): Ashraf 8/8, Eyad 8/8, Marslino 7/8, Moamen 9/9, Nadeem 8/8
  - Figure: `face_id_confusion.png`
- **Live** (`services/face_service.py`): a name is sent only after 3 consecutive identical results. The hub maps the face label to the user account (`users.face_label`), and Face ID and Bluetooth both feed the scenario.
- **Register from the tablet:** *My profile → Register my face* collects 20 different encodings and adds them to the model straight away.
- **Privacy:** only encodings are stored, never photos (`train_face.py --purge-photos` deletes the enrolment photos after training). *Delete my account* also deletes the face encodings, and the UI explains all of this.
- **Live test:** each team member was greeted by name on the tablet ("Welcome back, <name>. We recognised your face.").
- **Limitation:** there is no anti-spoofing. A photo of an enrolled person shown on a phone screen is also accepted, which we confirmed while testing. A liveness check (blink detection or depth sensing) would be future work.

## 7 · Facial expression monitoring + adaptive interface (1 mark) — trained

- **Our CNN** (`services/emotion_model.py`): 4 VGG-style blocks plus FC-256, about 5 M parameters, **trained from scratch**.
- **Dataset:** **FER-2013**, 48×48 grayscale faces, 7 emotions. Official split: 28,709 Training / 3,589 PublicTest (validation, used for model selection) / 3,589 **PrivateTest** (reported once).
- **Training** (`training/train_emotion.py`, Colab: `training/train_emotion.ipynb`): AdamW + OneCycle, label smoothing 0.1, mixed precision. Augmentation: random crop, flip, ±10° rotation, brightness and contrast. 60 epochs on the RTX 4060 (16 min); best epoch 56.
- **Result:** **71.8 % accuracy** and macro-F1 0.711 on PrivateTest, using flip test-time augmentation. For reference, human accuracy on FER-2013 is about 65 %.
  - Per-class F1: happy 0.90, surprise 0.82, disgust 0.77, neutral 0.70, angry 0.65, sad 0.59, fear 0.55
  - Figures: `emotion_training_curves.png`, `emotion_confusion.png`
  - DeepFace from Lab 6 is *not* used in the system. It could serve as a comparison baseline only.
- **Live** (`services/emotion_service.py`): Haar face → 48×48 crop → our CNN, with flip averaging → probabilities **averaged over 2 s** → hub. During experiments every sample is logged in `exp_emotions`.

**Adaptive interface** (`hub/adaptive.py`; each rule is shown in the Context panel):

| Emotion | Adaptation | Screenshot |
|---|---|---|
| angry / sad / fear / disgust for ≥ 3 s | **Simplified screen**: descriptions and secondary panels hidden, 2-column grid, bigger targets; a "Need a hand?" card with *Call staff*, plus *Switch to touch* if hand control is on | `06_…` |
| neutral and no interaction for 25 s | Help tip | — |
| happy for ≥ 2 s | Dessert, games and rewards suggestion; the "Something sweet to celebrate?" content | `05_…` |
| surprise while a dish is open | "Lighter on the wallet" box with **cheaper dishes** from the same category | `07_…` |

## 8 · Gaze tracking heatmap + adaptive interface (2 marks) — trained

**Method** (Lab 7 / **sho-87 webcam-eye-tracker**: collect eye images at known screen points, then train a model):

1. **Calibration screen** on the tablet (`web/gaze.js`, `17_gaze_calibration.png`): 21 dots (a 5×4 grid plus the centre, shuffled). For each one the eyes settle for 0.7 s, then samples are recorded for 1.3 s while the dot shrinks.
2. **Features** (`services/gaze_model.py`, MediaPipe Face Mesh with iris landmarks):
   - two eye crops, 36×60, rotated so the eyes are level and histogram-equalised
   - 10 geometric numbers: iris position in each eye, head position and scale, roll, yaw and pitch proxies
3. **Two models are trained per user:**
   - **ridge:** polynomial ridge regression on the geometric features
   - **cnn:** a small CNN on both eye crops plus the geometric features
4. **Evaluation:** 4 whole calibration *points* are held out (not random frames, which would leak). The error is reported in **pixels and degrees of visual angle** (15.6" screen at 60 cm). The better model is kept and retrained on all points, then saved to `models/gaze_<user>.pkl`. Samples are saved in `datasets/gaze/` so a general model can be trained on everyone's data.
5. **Live:** about 20 gaze points per second, smoothed. The hub writes **every point to `experiments/gaze/<pid>_<condition>_<task>.csv` as "x, y" pixels**, the same format as `labs/data-6.csv`.

**Result** (team member Ashraf, MacBook screen 1710 × 986 px, about 60 cm away; `reports/metrics/gaze_Ashraf_20261218-140244.json`):

| Model | Mean error on the 4 held-out points | |
|---|---|---|
| Ridge regression (geometric features) | 287 px | 5.5° |
| **CNN (eye crops + geometric features)** | **119 px** | **2.3°** |

- 816 samples from 21 calibration points: 660 for training, 156 (4 whole points) for testing.
- The CNN is 2.4× more accurate than the ridge baseline, so it was kept and retrained on all points.
- 2.3° is within the usual range for webcam eye tracking (about 2–5°). It is accurate enough to tell which dish card someone is looking at, but not which word.
- Degrees assume a 34.5 cm wide screen at 60 cm (`config.json`).
- Each person calibrates for themselves, so the model is per user.

**Heatmaps:**
- `tools/gaze_heatmap.py` uses a Gaussian kernel plus a JET colour map over a screenshot of the menu (`web/img/menu_screenshot.png`), per file, per participant or per condition (`--by-condition`).
- `reports/figures/heatmap_lab_data6.png` is the lab's own 49k-point `data-6.csv` rendered with our tool.
- The staff **Attention** page (`22_staff_attention.png`) draws a **live aggregated heatmap** and the **attention time per dish**.

**Adaptive interface:**

| Gaze behaviour | Adaptation |
|---|---|
| Dwell ≥ 1.5 s on a dish card | The card is highlighted with a "Caught your eye? Details / AR" chip, and the AR app shows that dish |
| Dishes with the most accumulated attention | Move up within their category (`attention_rank`) |
| The *order* button not looked at for 20 s while the cart has items | It pulses: a missed area gets emphasis |
| Looking away for 2 s | "Paused while you look away", and the session-reset timer does not run while a face is present |
| Gaze-assisted condition | Dwell opens the dish, and touch or pinch confirms (third experiment condition) |

## 9 · Record experiments for 5 users (1 mark)

**Experiment mode** on the tablet: Context panel → *Experiment mode* (`16_experiment_setup.png`). The full protocol, consent form, facilitator script and checklist are in `experiments/`.

- **Design:** within-subjects. Each participant uses **Touch** and **Hand gestures**, with **Gaze-assisted** optional. The order is counterbalanced from the participant number (alternating for 2 conditions, a Latin square for 3).
- **Same 4 tasks in every condition**, all with the lunch menu forced:
  1. Order a House burger and a Fresh orange juice.
  2. Find a vegetarian main under EGP 160 and order it.
  3. Order two Mint lemonades and one Chocolate sundae.
  4. Call staff.
- **Logged automatically to SQLite:**
  - completion time
  - success (cart checked against the target)
  - **errors** (wrong items added, quantity corrections, taps on disabled buttons)
  - **recognition failures** ("unknown" gestures, pinches on nothing)
  - **number of actions**
  - every event
  - the **emotion timeline**
  - **gaze points** (CSV)
- **After each condition, on the tablet:** **SUS** (10 items), **UES-SF** (12 items, O'Brien et al., 2018) and **satisfaction** (1–7), plus a comment.
- **Ethics:** consent is required before starting, IDs look like P01 (no names), and no video is stored.
- **Export:** `python -m tools.export_experiments` writes `experiments/data/*.csv`. The staff *Scenario & study* page shows progress.
- **No participant data was invented.** The team runs the 5 real sessions.

## 10 · Writing the results with ANOVA (2 marks)

`python -m analysis.analyze_experiments` produces, for each measure (time, success, errors, recognition failures, actions, SUS, UES-SF, satisfaction, negative-emotion share):
- descriptive statistics
- **one-way repeated-measures ANOVA** with statsmodels `AnovaRM`, cross-checked against our own sums of squares
- **partial η²**
- **Shapiro–Wilk** on the paired differences or residuals
- **Mauchly's sphericity test with Greenhouse–Geisser correction** when there are 3 conditions
- **Bonferroni-corrected paired t-tests** (with d_z)
- Wilcoxon or Friedman as non-parametric checks
- box plots with each participant's lines, and bar charts with 95 % CIs (`reports/figures/anova_*.png`)
- an **APA-style paragraph** per measure in `reports/experiment_results.md`, with the small-sample limitation (n = 5) stated

As the prompt required, the pipeline was tested on a **clearly labelled synthetic data set** (`--synthetic`), for both 2 and 3 conditions, and that output was **deleted**. The report will contain only real data.

## 11 · Heuristic evaluation (1 mark)

See `reports/heuristic_evaluation.md`. It evaluates the app against Nielsen's 10 heuristics and the 7 Lab 2 usability rules, with screenshot evidence, problems found, severity from 0 to 4, and fixes. The severe problems were fixed in the code.

---

## Reproducing everything

```bash
py -3.11 -m venv .venv && .venv\Scripts\activate
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
pip install -r requirements.txt
python -m training.download_datasets            # FER-2013, LFW, $1, $N, KTH, COCO annotations
python -m training.train_emotion                 # 16 min on an RTX 4060
python -m training.train_face
python -m training.train_dollar_gestures
python -m training.train_har_skeleton
python -m training.train_object_actions
python -m tools.make_table_card
python -m training.prepare_yolo_dataset --train 2000 --val 400 --synthetic 600
python -m training.train_yolo                    # 35 min
python -m unittest tests.test_hub_phase4         # 12 tests
python run_all.py --all                          # everything
```
