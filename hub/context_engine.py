"""
Context engine: decides WHICH content the UI should load, based on the
current context. Every decision is recorded in `rules_fired`, which the UI
shows in a small "context" panel so the evaluator can see why the screen changed.

Context sources
---------------
  time of day        -> system clock                (breakfast / lunch / dinner / late)
  who the user is    -> Bluetooth MAC -> users.json (name, language, age group, diet, favourites, points)
  person present     -> MediaPipe Pose skeleton     (attract screen vs. welcome)
  hand present       -> MediaPipe Hands skeleton    (gesture mode vs. touch hints)
  inside restaurant  -> Bluetooth beacon discovered (Games locked / unlocked)
  lighting           -> camera frame brightness     (warning + larger targets)
  hand distance      -> size of the hand skeleton   ("move closer" hint)
Phase IV (hub/adaptive.py)
  who the user is    -> face identification          (alongside Bluetooth)
  emotion            -> our FER-2013 CNN             (simplify / help / treats / cheaper)
  gaze               -> our calibrated gaze model    (dwell highlight, attention ranking, AR)
  objects            -> our YOLO11 model             (refill, games, served)
  actions            -> $1 on skeleton + objects     (wave = call staff ...)
  scenario stage     -> hub/scenario.py              (arrival ... games)
  staff content      -> context_content table (CRUD in staff.html)
"""
from datetime import datetime

from hub import adaptive

GREETINGS = {
    "en": {"breakfast": "Good morning", "lunch": "Good afternoon", "dinner": "Good evening", "late": "Welcome, night owl"},
    "ar": {"breakfast": "صباح الخير", "lunch": "مساء الخير", "dinner": "مساء الخير", "late": "أهلاً بك"},
}

PERIOD_LABEL = {
    "breakfast": "Breakfast menu",
    "lunch": "Lunch menu",
    "dinner": "Dinner menu",
    "late": "Late-night menu",
}


def meal_period(hour, periods_cfg):
    for name, (start, end) in periods_cfg.items():
        if start < end and start <= hour < end:
            return name
        if start > end and (hour >= start or hour < end):  # wraps midnight
            return name
    return "lunch"


def compute(menu, user, env, cfg, now=None, hour_override=None, contents=None, attention=None, scenario_stage=None):
    """
    menu: menu.json dict
    user: user dict from users.json, or None for a guest
    env:  {"person": bool, "hand": bool, "in_restaurant": bool,
           "brightness": float|None, "hand_size": float|None}
    """
    now = now or datetime.now()
    hour = hour_override if hour_override is not None else now.hour
    rules = []

    # ---------- 1. time of day ----------
    period = meal_period(hour, cfg["context"]["meal_periods"])
    rules.append(f"Time {hour:02d}:00 → {PERIOD_LABEL[period]}")

    # ---------- 2. who is the user ----------
    lang = (user or {}).get("language", "en")
    if lang not in GREETINGS:
        lang = "en"
    name = user["name"] if user else None
    greeting = GREETINGS[lang][period] + (f", {name}" if name else "")
    if user:
        how = "Face ID" if env.get("user_source") == "face" else "Bluetooth phone"
        rules.append(f"{how} recognised → user {name} ({user['id']})")
        if lang == "ar":
            rules.append("User language is Arabic → Arabic greeting and category names")
    else:
        rules.append("No known phone nearby → guest mode")

    age_group = (user or {}).get("age_group", "adult")
    diet = set((user or {}).get("diet", []))
    theme = "kids" if age_group == "child" else ("evening" if period in ("dinner", "late") else "day")
    if age_group == "child":
        rules.append("Child profile → kids theme, Kids category first, no caffeine or spicy items")
    if "vegetarian" in diet:
        rules.append("Vegetarian profile → only vegetarian dishes shown")

    # ---------- 3. which items to load ----------
    visible, hidden_reason = [], {}
    for item in menu["items"]:
        tags = set(item.get("tags", []))
        if item.get("available") is False:
            hidden_reason[item["id"]] = "Not available today"
            visible.append(item["id"])  # still shown, but cannot be added (FR-MENU-004)
            continue
        if period not in item["periods"]:
            hidden_reason[item["id"]] = f"Not served at {period}"
            continue
        if "vegetarian" in diet and "vegetarian" not in tags:
            hidden_reason[item["id"]] = "Not vegetarian"
            continue
        if age_group == "child" and ({"caffeine", "spicy"} & tags):
            hidden_reason[item["id"]] = "Not suitable for kids"
            continue
        visible.append(item["id"])

    cat_order = [c["id"] for c in menu["categories"]]
    if age_group == "child":
        cat_order.remove("kids")
        cat_order.insert(0, "kids")
    if period != "breakfast":
        # breakfast moves to the end outside the morning
        cat_order.remove("breakfast")
        cat_order.append("breakfast")
    # drop categories that ended up empty
    cats_with_items = {i["cat"] for i in menu["items"] if i["id"] in visible}
    cat_order = [c for c in cat_order if c in cats_with_items]

    favorites = [i for i in (user or {}).get("favorites", []) if i in visible]
    reorder = [i for i in (user or {}).get("last_order", []) if i in visible]
    if favorites:
        cat_order.insert(0, "foryou")
        rules.append(f"Favourites found → 'For you' category with {len(favorites)} dishes")

    featured = favorites[:2] or [i for i in visible if _is_signature(i, period)][:2]

    # ---------- 4. presence and sensing ----------
    person, hand = env.get("person", False), env.get("hand", False)
    screen_mode = "active" if (person or hand) else "attract"
    rules.append("Person skeleton detected → active screen" if person else
                 ("Hand detected → active screen" if hand else "Nobody in front of the camera → attract screen"))
    rules.append("Hand skeleton tracked → gesture control on" if hand else "No hand → touch hints shown")

    warnings = []
    b = env.get("brightness")
    low_light = b is not None and b < cfg["gesture"]["low_light_brightness"]
    if low_light:
        warnings.append({"id": "low_light", "text": "The room is dark, so gestures may be less accurate. You can also tap the screen."})
        rules.append(f"Low light (brightness {b:.0f}) → warning + larger targets")
    hs = env.get("hand_size")
    if hand and hs is not None and hs < cfg["gesture"]["hand_too_far_size"]:
        warnings.append({"id": "too_far", "text": "Move your hand a little closer to the camera."})
        rules.append("Hand skeleton small → 'move closer' hint")

    # ---------- 5. location (BLE beacon) ----------
    in_rest = env.get("in_restaurant", False)
    rules.append("Restaurant beacon found → Games unlocked" if in_rest else
                 "Restaurant beacon not found → Games locked")

    ctx = {
        "hour": hour,
        "meal_period": period,
        "period_label": PERIOD_LABEL[period],
        "greeting": greeting,
        "language": lang,
        "theme": theme,
        "screen_mode": screen_mode,
        "person_present": person,
        "hand_present": hand,
        "gesture_available": hand,
        "large_targets": low_light,
        "games_unlocked": in_rest,
        "user": _public_user(user),
        "visible_items": visible,
        "hidden_reason": hidden_reason,
        "category_order": cat_order,
        "favorites": favorites,
        "reorder": reorder,
        "featured": featured,
        "warnings": warnings,
        "rules_fired": rules,
    }
    # Phase IV: staff-managed context content + emotion / gaze / object adaptation
    return adaptive.apply(ctx, menu, user, env, contents or [], attention or {}, scenario_stage)


def _is_signature(item_id, period):
    return item_id in {"breakfast": ["b2", "s1"], "lunch": ["m1", "d1"],
                       "dinner": ["m5", "d2"], "late": ["n1", "d5"]}[period]


def _public_user(user):
    if not user:
        return None
    return {k: user.get(k) for k in ("id", "name", "language", "age_group", "diet", "points")}
