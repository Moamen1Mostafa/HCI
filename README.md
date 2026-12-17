# OLIVE / TABLE — Interactive Entertainment Restaurant Menu System (Phase II)

CS484 HCI, Fall 2026, MSA University.

This is a gesture-controlled restaurant menu. A tablet-style web page shows the menu. Python services track the customer's hand skeleton with **MediaPipe**, classify hand movements with **DollarPy**, and identify the customer by their phone's **Bluetooth**. All the parts talk to each other through **sockets**, and the screen loads **different content depending on the context**: time of day, who the customer is, whether someone is present, whether a hand is visible, lighting, and whether the phone is inside the restaurant.

---

## 1. How it fits the Phase II rubric

| Rubric item | Where it is in the project |
|---|---|
| Track human skeleton with MediaPipe and classify the movement with DollarPy | `services/tracker.py` tracks the 21-point hand skeleton and the body pose. `services/gesture_service.py` turns pinch-and-draw strokes into point lists. `services/gesture_recognizer.py` classifies them with `dollarpy.Recognizer` against the templates in `templates/`. |
| Use Bluetooth to capture the user ID and discover | `services/bluetooth_service.py` discovers nearby devices (PyBluez or bleak). `hub/hub.py → on_bt_scan()` matches each phone MAC address to a customer in `data/users.json` and detects the restaurant beacon. |
| Use socket programming to communicate between the parts | `common/protocol.py` holds the TCP JSON-lines protocol between the services and the hub. `hub/websocket.py` is a WebSocket server written by hand on raw `socket` (handshake plus frame encoding and decoding), used by the tablet and the phone. |
| Load different content based on context | `hub/context_engine.py`. Every rule that fires is listed live in the **🧠 Context** panel on screen. |
| Implementation of the Figma interface | Built from the team's Figma file (OLIVE / TABLE tokens, fonts, copy, photos): `web/index.html` (S-01…S-18), `web/staff.html` (S-19, S-20), `web/game.html` (P-01…P-03) |
| Survey & critical analysis | `python -m tools.analyze_survey responses.csv` → results table + one chart per question |
| Database | `hub/db.py` – SQLite file `data/restaurant.db` (users, menu, orders, points ledger, rewards, staff, audit). Created automatically; delete it to reset. |

## 2. Architecture

```
 ┌────────────────────┐   TCP :5050 (JSON lines)   ┌──────────────────────────┐  WebSocket :8765  ┌─────────────────┐
 │ gesture_service.py │ ─────────────────────────► │                          │ ────────────────► │ Tablet UI       │
 │ camera → MediaPipe │  presence, cursor, click,  │        hub/hub.py        │ ◄──────────────── │ web/index.html  │
 │ → DollarPy         │  gesture, palm             │  state + context engine  │  orders, redeem   └─────────────────┘
 └────────────────────┘                            │  + orders + game tokens  │
 ┌────────────────────┐   TCP :5050                │                          │  WebSocket :8765  ┌─────────────────┐
 │ bluetooth_service  │ ─────────────────────────► │  HTTP :8000 serves web/  │ ◄───────────────► │ Phone game page │
 │ discover devices   │  bt_scan (MAC, name, RSSI) └──────────────────────────┘                   │ web/game.html   │
 └────────────────────┘                                                                           └─────────────────┘
```

## 3. Setup (one time)

You need Python 3.10–3.12 (MediaPipe wheels may not exist for the newest Python) and Chrome.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install mediapipe opencv-python numpy dollarpy
pip install pybluez2          # or: pip install bleak
python -m tools.make_templates
```

The first time the camera starts, the MediaPipe model files (about 10 MB) are downloaded into `models/`, so you need internet access for that one run. The code works with both the new MediaPipe Tasks API and the old `mp.solutions` API.

## 4. Running it

```bash
python run_all.py              # hub + camera + Bluetooth, then opens http://localhost:8000
python run_all.py --bt-sim     # same, but Bluetooth is replaced by typed commands
python run_all.py --no-camera  # touch only
```

You can also run each part in its own terminal, which is clearer when you explain the sockets in the discussion:

```bash
python -m hub.hub
python -m services.gesture_service
python -m services.bluetooth_service
```

Press F11 in Chrome for full screen.

**Pages**
- Tablet (customer): http://localhost:8000
- Staff dashboard: http://localhost:8000/staff.html — demo logins `mona` / PIN `1234` (supervisor), `admin` / PIN `0000`
- Phone game: opened by scanning the QR code on the Games screen (phone must be on the same Wi-Fi as the laptop)

The database is created from `data/menu.json` and `data/users.json` on first run. Edit those, then delete `data/restaurant.db` to reload them.

### Register your own phones (important for the demo)
1. Open your phone's Bluetooth settings screen so the phone is discoverable.
2. Run `python -m services.bluetooth_service --list` and find your phone's MAC address.
3. Put that MAC address into `data/users.json` for Omar, Nadia or Ziad and delete `data/restaurant.db` — or simply use **Sign in with your phone → Register this phone** on the tablet, which saves it to the database.
4. For the **beacon**, use any device that stays in the room (a second phone, a laptop or an ESP32) and put its MAC address under `"beacons"`.

> Modern iPhones and Android phones often randomise their BLE address. Classic discovery (`pybluez2`) with the Bluetooth settings screen open is the most reliable way to get a stable MAC. If Bluetooth misbehaves on the day, use `--bt-sim` or the Context panel.

## 5. Gestures

| Gesture | Action |
|---|---|
| ✋ Open palm held for about 0.6 s | Turn hand control on (wakes the screen) |
| Move your hand | Move the cursor (anchored to the index-finger knuckle) |
| 🤏 Quick pinch (thumb + index) | Click whatever is under the cursor |
| Pinch, then swipe left / right | Next / previous category |
| Pinch, then swipe up / down | Scroll the dishes |
| Pinch, then draw a ⭕ circle | Open "My order" |
| Pinch, then draw a ✔ check mark | Add the open dish / place the order |
| Pinch, then draw an ❌ X | Back / cancel (release and pinch again quickly for the second line) |
| Pinch, then draw a 🔺 triangle | Call staff |

Every gesture also has a button you can tap. **"Use touch instead"** is visible on every screen.

### What are "templates"?
DollarPy (the $P recognizer) does not train a model. You give it a few **example drawings** of each movement; these are the templates. When you draw something new, DollarPy compares it with every template and returns the closest name and a score.

- `templates/default_templates.json` is generated by `tools/make_templates.py` (6 shapes with several variations each).
- `templates/recorded_templates.json` holds your own recorded examples, made with `python -m tools.record_templates`. Press 1–6 to choose a shape, pinch and draw it, press S to save, and press T to test. **Record about 5 samples of each shape per team member before the demo.** It makes recognition noticeably more reliable.
- $P ignores drawing direction, so DollarPy recognises a horizontal line (`swipe_h`) and the code reads left or right from the start and end points.

## 6. Context-aware content

| Context | Sensed by | What changes on screen |
|---|---|---|
| Time of day | clock (or the demo slider) | Breakfast, lunch, dinner or late-night menu. Items not served now are hidden ("Show the full menu" reveals them, greyed out). Greeting text and evening colours change. |
| Who the user is | Bluetooth MAC → `users.json` | Personal greeting, points, a "For you" category with favourites, "Order again", and the points earned on checkout |
| User's language | user profile | Arabic greeting and Arabic category names (Nadia) |
| Dietary profile | user profile | Only vegetarian dishes are shown (Nadia) |
| Child profile | user profile | Kids theme, Kids category first, no caffeine or spicy items (Ziad) |
| Person present | MediaPipe Pose skeleton | Attract screen ↔ welcome screen. The session resets after 45 s with nobody present (privacy on a shared device). |
| Hand present | MediaPipe Hands skeleton | Gesture mode and cursor, or touch hints |
| Lighting | camera brightness | Warning banner and larger touch targets |
| Hand distance | hand skeleton size | "Move your hand closer" hint |
| Inside the restaurant | Bluetooth beacon discovered | Games are unlocked or locked. The phone game page is refused if the beacon isn't found or the QR token has expired or been used. |

## 7. Demo script (about 4 minutes)

1. Start the app with nobody in front of the camera. The **attract screen** shows.
2. Step in front of the camera. The screen wakes up (pose skeleton). Bring Omar's phone close. The screen shows **"Good afternoon, Omar"** with his points and "Order again".
3. Show an open palm to turn hand control on. Open the **Interactive Menu** with a pinch.
4. Swipe to change category, pinch **+ Add** on a dish, draw a **circle** to open the order, then draw a **check mark** to place it. The success screen shows the order number and the points earned.
5. Open 🧠 Context and move the time slider to 19:00. The dinner menu loads. Switch the user to Nadia: the greeting and categories change to Arabic and only vegetarian dishes show. Tick "Low light": the warning appears and the targets get bigger.
6. Open **Games**. Unlocked because the beacon is present. Scan the QR code with a phone on the same Wi-Fi; the phone verifies and the game starts. Untick the beacon: Games become locked.

## 8. Files

```
run_all.py                 start everything
config.json                ports, thresholds, scan timing
common/protocol.py         TCP JSON-lines protocol + auto-reconnecting client
hub/hub.py                 central server: TCP + WebSocket + HTTP, state, orders, games
hub/websocket.py           WebSocket server written on raw sockets
hub/context_engine.py      context rules → which content to load
services/tracker.py        MediaPipe hand + pose skeleton (Tasks and legacy APIs)
services/gesture_service.py   camera loop, palm activation, pinch click, strokes, preview window
services/gesture_recognizer.py DollarPy wrapper + direction for swipes
services/bluetooth_service.py  device discovery (pybluez2 / bleak / --simulate)
tools/make_templates.py    generate default DollarPy templates
tools/record_templates.py  record your own templates with the camera
tools/simulator.py         keyboard simulator for every sensor event
data/menu.json, users.json menu, customers (MAC → profile), rewards
web/                       tablet UI + phone game page
```
