# 10-minute demo: all 11 Phase IV items

**Set-up before the grader arrives:**
- `python run_all.py --all` (or add `--bt-sim`)
- Unity scene in Play mode (or `ar.html` in a second window)
- staff dashboard open on a second screen and signed in as mona / 1234
- printed table card on the table, a cup and a phone nearby
- one team member enrolled for Face ID and calibrated for gaze

| Time | Item | What to do | What the grader sees |
|---|---|---|---|
| 0:00 | **2 Scenario** | Nobody in front of the camera → step in | attract → welcome; Context panel stepper: *arrived* |
| 0:30 | **6 Face ID** | Look at the camera | "Welcome back, Moamen. We recognised your face." → greeting, points, favourites; stepper: *identified → greeted*. Face service window shows the name and confidence |
| 1:15 | **1 CRUD (customer)** | My profile → favourite a dish, Save this order, rename it, change language | live update; explain that delete account also removes face encodings |
| 2:00 | **8 Gaze** | Look at the House burger for 2 s | card highlighted with "Caught your eye?"; AR banner; staff *Attention* page heatmap grows |
| 2:45 | **3 AR** | Tap *View in AR* (or keep looking) | Unity: the burger spins on the table card with name and price; open the juice → AR switches |
| 3:30 | **7 Emotion** | Smile, then frown for a few seconds (or the Context panel demo control) | smile → "Something sweet to celebrate?"; frown → simplified screen, "Need a hand?", Switch to touch; open a dish with a surprised face → "Lighter on the wallet" |
| 4:30 | **5 $1 skeleton** | Wave at the camera | "Body action: wave"; staff dashboard: *Table 08 waved for help*; the "Waved for us?" banner |
| 5:00 | **4 YOLO + 5 $1 objects** | Put the cup and the phone on the table; move the cup in a circle; lift the card | object window: boxes + track ids; Context panel: "YOLO sees cup, cell phone" → "Another drink?" / "Play while you wait"; circle → drinks; lift → AR |
| 6:00 | **1 CRUD (staff)** | Staff → Context content → New: "Lunch special" for lunch + happy, check *Who will see this*, Save; edit the price; delete → Undo | the tablet shows and updates the banner instantly; audit log entries |
| 7:00 | Ordering (touch vs gesture) | Place an order by hand gestures: palm, pinch, ⭕, ✔ | staff gets the order (✋ hand control); mark Completed → points posted; stepper *ordered → preparing → served → completed* |
| 7:45 | **9 Experiments** | Context panel → Experiment mode → show consent, P-code, counterbalancing, one task, the SUS / UES screen | staff *Scenario & study* shows the participant and trials |
| 8:45 | **10 ANOVA** | Open `reports/experiment_results.md` + `reports/figures/anova_*.png` | F, p, η²p per measure, assumptions, post-hoc, plots |
| 9:30 | **11 Heuristic evaluation** | Open `reports/heuristic_evaluation.md` | Nielsen + Lab 2 rules, severities, before / after screenshots of the fixes |
| 10:00 | Training evidence | `reports/phase4_technical.md` table | every model trained by us, with held-out accuracy and figures |

**If something misbehaves:** every sensor has a demo control in the Context panel (time, user, emotion, objects, actions, gaze dwell) and `python -m tools.simulator` sends the Phase II events.
