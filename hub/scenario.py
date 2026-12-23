"""
Context-awareness service for the project Scenario (rubric item 2).

The Scenario, step by step (what happens at one table; the hub keeps one Scenario per table):

  1. idle        nobody at the table              -> attract screen
  2. arrived     camera sees a person / a face     -> screen wakes up
  3. identified  face ID or Bluetooth phone       -> we know who it is (or guest)
  4. greeted     personal greeting                -> language, diet, kids theme, favourites
  5. browsing    menu for the time of day          -> emotion + gaze adapt the menu
  6. ordered     order sent to the kitchen
  7. preparing   staff start preparing
  8. served      staff mark it ready / YOLO sees a plate or bowl on the table
  9. completed   staff complete it                 -> loyalty points posted
 10. playing     phone game started (beacon proves the guest is inside)
 11. left        nobody for a while                -> session reset (privacy)

Every transition is stored in SQLite (scenario_log) with a timestamp and the
event that caused it, so the experiments can measure how long each step takes.
The current stage and the recent history are shown in the tablet's Context panel.
"""
import secrets
import time

STAGES = ["idle", "arrived", "identified", "greeted", "browsing", "ordered", "preparing",
          "served", "completed", "playing", "left"]
LABELS = {
    "idle": "Waiting for a guest", "arrived": "Guest arrived", "identified": "Guest identified",
    "greeted": "Greeted", "browsing": "Browsing the menu", "ordered": "Order sent",
    "preparing": "Kitchen preparing", "served": "Food served", "completed": "Completed · points posted",
    "playing": "Playing a game", "left": "Guest left",
}


class Scenario:
    def __init__(self, db, table="08", on_change=None):
        self.db = db
        self.table = table
        self.on_change = on_change  # called after every transition (updates the staff page live)
        self.stage = "idle"
        self.session = None
        self.since = time.time()
        self.history = []  # recent transitions, newest last

    def _go(self, stage, event, detail=""):
        if stage == self.stage:
            return False
        now = time.time()
        if stage == "arrived" or self.session is None:
            self.session = time.strftime("S%y%m%d-%H%M%S-") + secrets.token_hex(2)
        took = now - self.since
        self.db.log_scenario(self.session, stage, event, detail, now, self.table)
        self.history.append({"stage": stage, "label": LABELS[stage], "event": event, "detail": detail,
                             "t": now, "after_s": round(took, 1)})
        self.history = self.history[-12:]
        print(f"[scenario] table {self.table}: {self.stage} -> {stage}  ({event}{': ' + detail if detail else ''}, after {took:.1f}s)")
        self.stage, self.since = stage, now
        if stage == "left":
            self.session = None
        if self.on_change:
            self.on_change()
        return True

    # ---- events coming from the hub ----
    def on_presence(self, present):
        if present and self.stage in ("idle", "left"):
            return self._go("arrived", "camera", "person / face detected")
        return False

    def on_absence_reset(self):
        changed = self._go("left", "absence", "nobody at the table")
        self.stage = "idle"
        if changed and self.on_change:
            self.on_change()
        return changed

    def on_identified(self, user, source):
        if self.stage in ("idle", "left", "arrived"):
            if self.stage in ("idle", "left"):
                self._go("arrived", source, "guest present")
            self._go("identified", source, user["name"] if user else "guest")
            return self._go("greeted", "context", f"greeting for {user['name']}" if user else "guest greeting")
        return False

    def on_screen(self, screen, user):
        if screen in ("home", "menu") and self.stage in ("idle", "left", "arrived"):
            self.on_identified(user, "touch")
        if screen == "menu" and self.stage in ("greeted", "identified"):
            return self._go("browsing", "ui", "menu opened")
        if screen == "games" and self.stage in ("ordered", "preparing", "served", "completed"):
            return False  # stage changes only when a game actually starts
        return False

    def on_order(self, ref):
        return self._go("ordered", "order", ref)

    def on_status(self, status, ref):
        target = {"preparing": "preparing", "ready": "served", "completed": "completed"}.get(status)
        return self._go(target, "staff", f"{ref} {status}") if target else False

    def on_objects(self, objects):
        if self.stage in ("ordered", "preparing") and ({"bowl", "sandwich", "cake"} & set(objects)):
            return self._go("served", "yolo", "food on the table")
        return False

    def on_game(self, game):
        return self._go("playing", "games", game)

    def state(self):
        return {"stage": self.stage, "label": LABELS[self.stage], "session": self.session,
                "for_s": round(time.time() - self.since), "steps": STAGES[:10],
                "history": self.history[-8:]}
