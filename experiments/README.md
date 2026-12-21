# User study: touch vs. hand gestures (rubric items 9 and 10)

**Research question:** at a restaurant table tablet, how do **touch** and **hand-gesture** ordering compare in task time, errors, usability (SUS), engagement (UES-SF) and satisfaction? **Gaze-assisted** ordering is an optional third condition.

| | |
|---|---|
| Design | within-subjects, 1 factor (interaction technique) with 2 levels (3 with gaze), counterbalanced |
| Participants | **5** (n = 5): adults who have not used the system before. Team members do not take part. |
| Tasks | the same 4 tasks in every condition (shown in the experiment bar on the tablet) |
| Measures (automatic) | completion time, success, errors / wrong selections, recognition failures, number of actions, every interaction event, emotion timeline (our CNN), gaze points (CSV) |
| Measures (questionnaire) | SUS (10 items), UES short form (12 items), satisfaction (1–7), comments, final preference |
| Analysis | one-way repeated-measures ANOVA per measure: `python -m analysis.analyze_experiments` |
| Time | about 20–25 minutes per participant |

## Tasks

| ID | Task (read aloud, also shown on the tablet) | Correct when |
|---|---|---|
| T1 | Order a House burger and a Fresh orange juice. | the cart is exactly 1 × House burger + 1 × Fresh orange juice when the order is placed |
| T2 | Find a vegetarian main course under EGP 160, add one, and place the order. | the cart is exactly 1 × Garden fattoush or 1 × Koshari bowl |
| T3 | Order two Mint lemonades and one Chocolate sundae. | the cart is exactly 2 × Mint lemonade + 1 × Chocolate sundae |
| T4 | You need help: ask a member of staff to come to your table. | "Call staff" is triggered (button, help sheet or △ gesture) |

The menu is forced to **lunch (13:00)** during trials so every participant sees the same dishes.

## Counterbalancing

The order comes from the participant number and is shown before starting:

| Participants | Order (2 conditions) |
|---|---|
| P01, P03, P05 | Touch → Hand gestures |
| P02, P04 | Hand gestures → Touch |

With 3 conditions, rows of a Latin square are used (P01: T-G-Z, P02: G-Z-T, P03: Z-T-G, …).

## Running a session

1. `python run_all.py --all` (camera, face, emotion, gaze, objects, actions). Open the tablet in Chrome at full screen (F11).
2. Optional: calibrate gaze with the participant (Context panel → *Calibrate gaze*). This is required for the gaze condition.
3. Context panel → **Experiment mode**. Read the consent text, tick consent, enter the ID (P01…), choose the conditions, then **Start the session**.
4. For each condition:
   - give a 1-minute practice with that method (not recorded)
   - press **Start task**, read the task aloud and let the participant work
   - the trial ends automatically when the order is placed or staff are called; *Give up* ends it as failed
5. After the 4 tasks of a condition, the participant fills SUS, UES-SF and satisfaction on the tablet.
6. After all conditions, ask the final preference question and note it on the checklist.
7. After all 5 participants: `python -m tools.export_experiments`, then `python -m analysis.analyze_experiments`, then copy `reports/experiment_results.md` into the report.

**Same screen for everyone.** In Experiment mode the tablet keeps one layout: the emotion-adaptive
"simpler screen" and "larger buttons" modes are switched off, so input method is the only thing that
changes between conditions. Messages (light warning, "Need a hand?", offers) still appear, but only in
the fixed strip under the session bar, so they never move the dishes. Orders placed before
**Start task** is pressed are not sent.

Gaze heatmaps per participant and per condition: `python -m tools.gaze_heatmap --by-condition`.

## Files

| File | What it is |
|---|---|
| `consent_form.md` | Consent text (also shown on the tablet) |
| `facilitator_script.md` | Word-for-word script for the facilitator |
| `checklist.md` | Per-participant checklist (print 5) |
| `data/` | CSV export (created by `tools.export_experiments`; not in git) |
| `gaze/` | Gaze points per trial, `x, y` pixels (not in git) |

**Do not invent or edit participant data.** If a session goes wrong, note it on the checklist and keep the data, or exclude it and say so in the report.
