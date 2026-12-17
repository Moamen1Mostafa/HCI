# Facilitator script

*Read the parts in quotes. Keep your voice neutral, and don't help with the tasks unless the participant is stuck for more than 60 seconds. If that happens, note it on the checklist.*

## Before the participant arrives (5 min)
- `python run_all.py --all`; the tablet is in full screen and the camera preview windows are visible to you, not the participant.
- Check the Context panel: Hands, Face ID, Emotion, Gaze and YOLO dots are green.
- Restart the hub between participants for a clean menu state (`Ctrl+C`, then `python run_all.py --all` again).
- Lighting: face lit from the front, no strong window behind the participant.

## Welcome (2 min)
> "Thank you for coming. Today we are testing a restaurant menu on a tablet, not you. There are no wrong answers, and if something is hard, that is useful for us to know. You will order some food in two different ways, then answer short questions. It takes about 20 minutes."

Read the consent form (also on the tablet), answer questions, and let them sign. In **Experiment mode**, enter the participant code, tick consent and start the session.

## Gaze calibration (only if gaze is used, 2 min)
> "First, please look at each dot on the screen until it shrinks. Keep your head comfortable and still."

## For each condition

### Practice (1 min, not recorded)
**Touch:**
> "In this part you use the screen like any touch screen. Take a minute to look around the menu."

**Hand gestures:**
> "In this part you control the tablet with your hand, without touching it. Raise an open palm to start. Move your hand to move the cursor. Pinch your thumb and index finger and release to select. Pinch and draw a circle to open your order, and a check mark to confirm. Try it for a minute."

**Gaze-assisted:**
> "Look at a dish for a moment and it opens. Then confirm with a tap or a pinch."

### Tasks
For each task, press **Start task**, then read:
> "Task [n]: [task text shown in the bar]. Tell me when you think you are done."

The trial ends automatically when the order is placed or staff are called. If the participant says they can't do it, press **Give up**.

### Questionnaires
> "Please answer these questions about the [method] you just used. Answer quickly; your first impression is best."

## End (2 min)
> "Which method would you choose in a restaurant, and why? Was anything confusing or tiring?"

Write the answer on the checklist.
> "Thank you very much. Your data is saved only under your code."
