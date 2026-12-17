"""
Phase IV context rules: context-based CONTENT selection + ADAPTIVE interface.

Called by context_engine.compute() after the Phase II rules. Adds to the
context sent to the tablet:

  content    staff-managed rows (context_content table) whose conditions match now
  adaptive   flags the tablet uses to change its layout:
               simplify        hide secondary panels, larger targets (negative emotion)
               offer_help      show the "Need help? Call staff" card
               suggest_touch   gesture mode + frustration -> propose touch
               help_tip        confused / long idle -> show a short how-to tip
               cheaper         surprise while looking at a price -> cheaper alternatives
               treat           happy -> dessert / games / rewards suggestions
               attention_rank  dishes ordered by gaze attention (most looked-at first)
               gaze_item       dish the customer is looking at right now (dwell)
               ar_item         dish to show in AR (Unity) right now
  emotion    smoothed emotion from services/emotion_service.py

Every decision is appended to rules_fired so the Context panel explains it.
"""
import time
from datetime import datetime

NEGATIVE = {"angry", "sad", "fear", "disgust"}


# ---------------------------------------------------------------- content matching
def _match(cond, facts):
    """Returns (ok, reasons). Every condition present must hold; missing ones always match."""
    reasons = []
    for key, want in cond.items():
        have = facts.get(key)
        if key in ("meal_period", "emotion", "scenario_stage", "weekday", "action"):
            ok = have in (want if isinstance(want, list) else [want])
        elif key == "user_ids":
            ok = have in want
        elif key in ("age_group", "language"):
            ok = have == want
        elif key == "diet":
            ok = want in (have or [])
        elif key in ("identified", "presence", "beacon"):
            ok = bool(have) == bool(want)
        elif key == "gaze_interest":
            ok = bool(set(want) & set(have or []))
        elif key == "objects_present":
            ok = all(o in (have or {}) for o in want)
        elif key == "objects_absent":
            ok = all(o not in (have or {}) for o in want)
        else:
            ok = False
        if not ok:
            return False, []
        reasons.append(f"{key}={want}")
    return True, reasons


def select_content(contents, facts, today=None):
    today = (today or datetime.now().date()).isoformat()
    out = []
    for c in contents:
        if not c["active"]:
            continue
        if c.get("start_date") and today < c["start_date"]:
            continue
        if c.get("end_date") and today > c["end_date"]:
            continue
        ok, why = _match(c["conditions"], facts)
        if ok:
            out.append({k: c[k] for k in ("id", "title", "body", "kind", "item_ids", "ar_model", "image", "priority")}
                       | {"why": ", ".join(why) or "always"})
    out.sort(key=lambda c: -c["priority"])
    return out


# ---------------------------------------------------------------- main entry
def apply(ctx, menu, user, env, contents, attention, scenario_stage, now=None):
    now = now or time.time()
    rules = ctx["rules_fired"]
    items = {i["id"]: i for i in menu["items"]}

    emotion = env.get("emotion")
    emo_conf = env.get("emotion_conf") or 0
    emo_for = now - env["emotion_since"] if env.get("emotion_since") else 0
    idle_for = now - env["last_ui"] if env.get("last_ui") else 0
    gaze_interest = [i for i, t in (env.get("gaze_interest") or {}).items() if now - t < 90]
    objects = env.get("objects") or {}
    action = env.get("action") if env.get("action_t") and now - env["action_t"] < 20 else None

    facts = {
        "meal_period": ctx["meal_period"], "emotion": emotion, "user_ids": (user or {}).get("id"),
        "age_group": (user or {}).get("age_group", "adult"), "diet": (user or {}).get("diet", []),
        "language": ctx["language"], "identified": bool(user), "gaze_interest": gaze_interest,
        "presence": ctx["person_present"] or env.get("face"), "beacon": ctx["games_unlocked"],
        "weekday": datetime.now().weekday(), "objects_present": objects, "objects_absent": objects,
        "scenario_stage": scenario_stage, "action": action,
    }

    # ---- 1. staff-managed content (CRUD) ----
    content = select_content(contents, facts)
    content = [c for c in content if all(i in ctx["visible_items"] for i in c["item_ids"])
               or c["kind"] in ("banner", "tip", "ar")]
    for c in content[:4]:
        rules.append(f"Content #{c['id']} '{c['title']}' ← {c['why']}")

    # ---- 2. emotion-adaptive interface ----
    a = {"simplify": False, "offer_help": False, "suggest_touch": False, "help_tip": None,
         "cheaper": [], "treat": False, "attention_rank": {}, "gaze_item": None, "ar_item": None}
    if emotion:
        rules.append(f"Emotion (our CNN, smoothed 2 s): {emotion} {emo_conf:.0%} for {emo_for:.0f} s")
    if emotion in NEGATIVE and emo_for >= 3:
        a["simplify"] = a["offer_help"] = True
        ctx["large_targets"] = True
        rules.append(f"Negative emotion ({emotion}) sustained → simpler screen, larger targets, 'Need help?' card")
        if env.get("input_mode") == "gesture":
            a["suggest_touch"] = True
            rules.append("…and hand control is on → suggest switching to touch")
    if emotion in (None, "neutral") and idle_for > 25 and ctx["screen_mode"] == "active":
        a["help_tip"] = "Tip: tap a dish photo to see details, then tap Add. Everything also works by hand gestures."
        rules.append(f"No interaction for {idle_for:.0f} s (neutral) → show a help tip")
    if emotion == "surprise" and env.get("viewing_item") in items:
        it = items[env["viewing_item"]]
        a["cheaper"] = [i["id"] for i in menu["items"] if i["cat"] == it["cat"] and i["price"] < it["price"]
                        and i["id"] in ctx["visible_items"] and i.get("available", True)][:3]
        if a["cheaper"]:
            rules.append(f"Surprise while viewing {it['name']} (EGP {it['price']}) → cheaper alternatives")
    if emotion == "happy" and emo_for >= 2:
        a["treat"] = True
        rules.append("Happy → suggest dessert, games and rewards")

    # ---- 3. gaze-adaptive interface ----
    if env.get("gaze_item") and now - env.get("gaze_item_t", 0) < 4:
        a["gaze_item"] = env["gaze_item"]
        rules.append(f"Gaze dwell on {items.get(env['gaze_item'], {}).get('name', env['gaze_item'])} → highlight + details/AR")
    if attention:
        ranked = sorted(attention.values(), key=lambda r: -r["dwell_ms"])
        a["attention_rank"] = {r["item_id"]: n for n, r in enumerate(ranked)}
        top = [items[r["item_id"]]["name"] for r in ranked[:2] if r["item_id"] in items]
        if top:
            rules.append(f"Gaze attention heatmap → most looked-at dishes move up ({', '.join(top)})")
    if env.get("face") is False and ctx["screen_mode"] == "active" and env.get("gaze_on"):
        rules.append("Customer looking away → timers paused")

    # ---- 4. AR: which dish Unity should show ----
    ar = next((c for c in content if c["kind"] == "ar"), None)
    if env.get("ar_item"):
        a["ar_item"] = env["ar_item"]
    elif ar and ar["item_ids"]:
        a["ar_item"] = ar["item_ids"][0]
    if a["ar_item"]:
        rules.append(f"AR (Unity/Vuforia) shows: {items.get(a['ar_item'], {}).get('name', a['ar_item'])}")

    # ---- 5. objects (YOLO) and skeleton actions ($1) ----
    if objects:
        rules.append("YOLO sees on the table: " + ", ".join(f"{k}×{v}" for k, v in objects.items()))
    if action:
        rules.append(f"$1 action recognised: {action}")

    ctx.update({"content": content, "adaptive": a, "emotion": emotion, "emotion_conf": emo_conf,
                "objects": objects, "gaze_interest": gaze_interest, "face_present": env.get("face"),
                "scenario_stage": scenario_stage})
    return ctx
