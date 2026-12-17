# Heuristic evaluation — OLIVE / TABLE (Phase IV)

**What was evaluated:** the customer tablet (`web/index.html`), the staff workspace (`web/staff.html`), the experiment mode and the web AR page. Screens are in `reports/screenshots/` and were captured with `python -m tools.capture_screens`. Screens from before the fixes are in `reports/screenshots/before_fixes/`.

**Method:** each screen was walked through for the core tasks (order a dish, find a vegetarian dish, use rewards, call staff, manage content as staff, run an experiment). Each screen was checked against:
1. **Nielsen's 10 usability heuristics** (Nielsen, 1994)
2. **The Lab 2 usability rules**: Navigation, Familiarity, Consistency, Error prevention, Feedback, Visual clarity, Flexibility & efficiency

**Severity (Nielsen):**

| Level | Meaning |
|---|---|
| 0 | Not a problem |
| 1 | Cosmetic |
| 2 | Minor |
| 3 | Major (fix with high priority) |
| 4 | Catastrophe (fix before release) |

The team should repeat this with 3–5 independent evaluators and merge the findings. This document is the first evaluator's pass.

## Summary of problems found

| # | Problem | Heuristic / Lab 2 rule | Severity | Status |
|---|---|---|---|---|
| P1 | One frozen tablet tab could block the hub's broadcasts, so **every** tablet stopped updating | Error recovery · Feedback | **4** | **Fixed**: 3 s send timeout drops the stuck client (`hub/websocket.py`) |
| P2 | The session bar showed the detected emotion ("😠 Angry") to the guest: intrusive and embarrassing at a shared table | Match with the real world · Aesthetic | **3** | **Fixed**: guests see a neutral "✨ Adapted for you"; labels only in the facilitator panel |
| P3 | Switching to hand control was not reported to the hub, so the "frustrated + gestures → suggest touch" adaptation never fired | Help users recover from errors · Flexibility | **3** | **Fixed**: `setInputMode()` reports the mode |
| P4 | The demo Context panel (change user, time, emotion) is reachable by any customer | Error prevention · Security | **3** | **Fixed**: `index.html?kiosk=1` hides it on real tables; kept for the course demo |
| P5 | "Touch ✓ / Hand control" was one outlined button; it was unclear which mode was on and what a tap would do | Visibility of status · Consistency | 2 | **Fixed**: segmented control with the active mode filled (`aria-pressed`) |
| P6 | Saving and renaming an order used the browser's native `prompt()` dialog: off-brand, and impossible to use by hand gesture | Consistency · Flexibility & efficiency | 2 | **Fixed**: one-tap save with an automatic name ("Friday lunch"); inline rename in My profile |
| P7 | The idle help tip also appeared on the Welcome (attract) screen | Aesthetic and minimalist design | 2 | **Fixed**: tip only on Home, Menu and Review |
| P8 | Content banners used tiny vertical labels ("RECOMMENDATION") that were hard to read | Visual clarity | 1 | **Fixed**: horizontal labels in guest language ("For you", "Offer", "Tip", "AR") |
| P9 | Experiment set-up: condition checkboxes wrapped badly | Visual clarity | 1 | **Fixed** |
| P10 | Several dishes have no photo (an emoji on a grey tile) next to dishes with photos | Consistency · Recognition over recall | 2 | **Open**: needs photography of the real dishes (Figma photo slots exist) |
| P11 | In simplified mode (frustration) dish descriptions are hidden; ingredients are one more tap away | Flexibility · Visual clarity (trade-off) | 1 | Accepted: details stay one tap away |
| P12 | Gaze calibration gives its accuracy only at the end; a poor calibration can silently make gaze adaptation noisy | Visibility of status | 2 | Partly addressed: the error in px and ° is shown after training; recalibrate if > 150 px |
| P13 | Hand gestures (pinch + draw) must be learned; first-time users rely on the help sheet | Recognition rather than recall | 2 | Mitigated: every gesture has a visible button, hints on the menu, Help sheet; measured in the study |

## Nielsen's 10 heuristics

**1. Visibility of system status — good.**
- The session bar always shows the table, who is signed in, the points and whether the camera is on or off with hand or touch mode (`03_menu_lunch.png`).
- The hand cursor, pinch state and DollarPy match percentage give live feedback.
- Order status updates live (received → preparing → ready → completed).
- The scenario stepper and the sensor dots show what the system knows (`09_context_panel.png`).
- Problems: P5 (fixed) and P12 (partly addressed).

**2. Match between system and the real world — good.**
- Restaurant language throughout ("Your order", "Call staff to Table 08", "Points post when staff mark your order completed").
- Arabic greetings and categories for Arabic-speaking guests (`10_nadia_breakfast_arabic.png`).
- Meal-period menus follow the clock.
- The AR card is a physical table card, a familiar object.
- Problem: P2 (fixed). Telling a guest that they look angry breaks social norms.

**3. User control and freedom — good.**
- Undo on every add and remove toast.
- "Keep my points" on redemption.
- "Not you? Continue as guest" when face or Bluetooth recognises someone.
- "Use touch instead" on every screen.
- Staff deletions of content have Undo.
- *Delete my account and face data* in My profile.
- The adaptive interface never locks anything; it only adds help and suggestions.

**4. Consistency and standards — good.**
- One design system: Lora + Inter, forest / terracotta / sage tokens from the Figma kit, used on the tablet, staff pages, experiment and AR pages.
- The same button styles mean the same action.
- Touch and pinch use the same click path (`data-target`).
- Problems: P5, P6 (fixed) and P10 (open).

**5. Error prevention — good.**
- The order review screen and the deliberate ✔ gesture are needed to place an order (hovering never commits).
- Unavailable dishes are disabled and removed from open carts.
- Duplicate orders are prevented by an idempotency key.
- Redemption asks for confirmation.
- Staff content forms validate before saving, and the hub validates again.
- Experiment mode requires consent and a "P01"-style ID (no names).
- Problem: P4 (fixed).

**6. Recognition rather than recall — mostly good.**
- Dish photos, prices and tags are visible.
- Gesture hints are on the menu, with a Help sheet listing every gesture.
- "Order again" and saved orders mean nothing has to be remembered.
- Problem: P13 (gestures are recall-based by nature; this is exactly what the touch vs. gesture study measures).

**7. Flexibility and efficiency of use — good.**
- Touch, hand gestures, gaze dwell, body actions (wave = call staff) and object actions (lift the card = AR) are all alternative routes to the same commands.
- Saved orders, favourites and "Order again" give experienced guests shortcuts.
- Problems: P3, P6 (fixed).

**8. Aesthetic and minimalist design — good.**
- At most two content banners at a time, one in simplified mode.
- In simplified mode secondary panels are hidden and targets get larger (`06_emotion_angry_simplified.png`).
- Problems: P7, P8 (fixed).

**9. Help users recognise, diagnose and recover from errors — good.**
- Plain messages say what to do next: "Movement not recognised — try again slowly, or pinch a button instead", "We can't see that phone any more…", "The face service isn't running. Start it with…".
- Sustained frustration triggers a "Need a hand?" card with Call staff and Switch to touch.
- Problems: P1, P3 (fixed).

**10. Help and documentation — good.**
- Help / Call staff is on every screen, with the gesture help sheet.
- The privacy text explains Bluetooth, face encodings and camera use where they are relevant.
- Tips appear after idle time.
- The README has the facilitator script and demo script.

## Lab 2 usability rules

| Rule | Evidence in OLIVE / TABLE | Problems |
|---|---|---|
| **Navigation** | Fixed top navigation (Menu / Rewards / Games / Order) on every screen; the active tab is highlighted; Back by ✕ gesture or the close buttons; category rail on the left; the staff workspace uses the same tab pattern | — |
| **Familiarity** | Restaurant-menu cards with photo, name and price; a cart called "Your order"; standard icons (heart, cube for AR, hand); a printed table card for AR | P13 |
| **Consistency** | One token set and font pair across 5 pages; every action has the same button style; the same confirmation pattern for orders and rewards | P5, P6, P10 |
| **Error prevention** | Review before order, idempotent orders, disabled unavailable dishes, confirmations, validated staff forms, consent gate | P4 |
| **Feedback** | Toasts with Undo, the pinch cursor, gesture match %, live order status, the "Adapted for you" note, "● on the tablet now" next to staff content, the scenario log | P2, P12 |
| **Visual clarity** | Large serif headings, at least 52 px targets (62 px in low light and simplified mode), at most two banners, "Recommended now" chips instead of extra lists | P8, P10 |
| **Flexibility & efficiency** | Five input modalities, favourites, saved orders, Order again, staff filters, keyboard simulator for demos | P3, P6 |

## How the adaptive features were checked against the heuristics

Every adaptation keeps the user in control. It only adds a suggestion or larger targets, never hides the path the guest is on. Each one is also explained in the Context panel for evaluators (`rules_fired`). An adaptation that removed options or moved buttons while someone was looking at them would break heuristics 3 and 4. That is why attention-based re-ranking only reorders dishes *within* a category and only applies on the next render, never under the guest's cursor.
