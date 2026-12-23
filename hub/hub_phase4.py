"""
Phase IV part of the hub (mixed into hub.Hub).

  * new sensor modules  face_id, emotion, gaze, objects, action  -> context + tablet
  * AR socket server    Unity (C# TcpClient, Lab 4 pattern) on port 5000
  * customer CRUD       profile, favourites, saved orders, face registration, delete account
  * staff CRUD          context_content create / read / update / delete + "who will see this" preview
  * experiments         participants, trials, events, questionnaires, emotion timeline, gaze CSV
"""
import csv
import json
import os
import socket
import threading
import time
from datetime import datetime

from common.protocol import ROOT, encode

GAZE_DIR = os.path.join(ROOT, "experiments", "gaze")
SKELETON_ACTIONS = {  # $1 skeleton action -> what it does
    "wave": "Call a waiter",
    "clap": "Open the games",
    "boxing": "Back / dismiss",
}
OBJECT_ACTIONS = {  # $1 object-trajectory action -> what it does
    "circle": "Refill: suggest drinks",
    "shake": "Call staff",
    "lift": "Show the featured dish in AR",
}
# YOLO misses an object in some frames (a hand in front, motion blur, ~3 detections a second on CPU).
# A cup on the table does not vanish for half a second, so an object stays "present" until it has not
# been seen for this long; otherwise the offers that depend on it would flicker on and off.
OBJECT_HOLD_S = 2.5
# While the guest points and pinches with hand control, or reaches out to touch the screen, their arm
# movements look like "boxing", "wave" or "clap" to the body-action recogniser (it has no "no action"
# class), which then sent the screen Back, called a waiter or opened the games mid-choice. Body actions
# are ignored until the guest has not used the tablet (hand or touch) for this long.
HAND_IN_USE_S = 3.0


class Phase4Mixin:
    # ================================================================ modules
    def send_module(self, name, msg):
        with self.module_lock:
            sock = self.module_socks.get(name)
            if not sock:
                return False
            try:
                sock.sendall(encode(msg))
                return True
            except OSError:
                return False

    def on_phase4_module(self, name, msg):
        t = msg.get("type")
        handler = getattr(self, "mod_" + t, None)
        if handler:
            handler(msg)

    # ---- face identification ----
    def mod_face_id(self, msg):
        faces = int(msg.get("faces", 0))
        was = self.env.get("face")
        self.env["face"] = faces > 0
        if faces:
            self.last_someone = time.time()
            self.scenario.on_presence(True)
        label, conf = msg.get("label"), float(msg.get("confidence") or 0)
        changed = was != self.env["face"]
        if label and label != "unknown" and label != self.face_user_label:
            u = self.db.user_for_face(label)
            if u:
                self.face_user_label = label
                if not self.user or self.user["id"] != u["id"]:
                    print(f"[hub] user identified by Face ID: {u['name']} ({conf:.0%})")
                    self.user, self.guest_forced, self.env["user_source"] = u, False, "face"
                    self.scenario.on_identified(u, "face")
                    self.broadcast({"type": "toast", "text": f"Welcome back, {u['name']}. We recognised your face.", "kind": "ok"})
                    changed = True
        if changed:
            self.recompute()
        self.broadcast({"type": "face", "faces": faces, "label": label, "confidence": conf})

    def mod_face_enroll_progress(self, msg):
        self.broadcast(dict(msg, type="face_enroll_progress"))

    def mod_face_enroll_result(self, msg):
        if msg.get("ok") and msg.get("user_id"):
            self.db.set_face(msg["user_id"], msg["label"])
            self.face_user_label = msg["label"]
        self.broadcast(dict(msg, type="face_enroll_result"))
        self.push_staff()

    # ---- emotion ----
    def mod_emotion(self, msg):
        emo = msg.get("emotion") if msg.get("face", True) else None
        if emo != self.env["emotion"]:
            self.env["emotion"], self.env["emotion_since"] = emo, time.time() if emo else None
        self.env["emotion_conf"] = float(msg.get("conf") or 0)
        if self.exp and emo:
            self.db.exp_emotion(self.exp["pid"], self.exp["condition"], self.exp["trial_id"], time.time(), emo,
                                self.env["emotion_conf"])
        self.broadcast({"type": "emotion", "emotion": emo, "conf": self.env["emotion_conf"], "scores": msg.get("scores")})
        self.recompute()

    # ---- gaze ----
    def mod_gaze(self, msg):
        on = bool(msg.get("on_screen", True))
        self.env["gaze_on"] = True
        if msg.get("face") is not None:
            self.env["face"] = bool(msg["face"])
        if on and msg.get("x") is not None:
            px = (round(msg["x"] * self.screen_px[0]), round(msg["y"] * self.screen_px[1]))
            self.gaze_recent.append(px)
            if len(self.gaze_recent) > 20000:
                self.gaze_recent = self.gaze_recent[-15000:]
            self.write_gaze(px)
        self.broadcast({"type": "gaze", "x": msg.get("x"), "y": msg.get("y"), "on_screen": on})

    def mod_gaze_calib_status(self, msg):
        self.broadcast(dict(msg, type="gaze_calib_status"))

    def mod_gaze_calib_result(self, msg):
        print(f"[hub] gaze model trained: {msg.get('summary')}")
        self.broadcast(dict(msg, type="gaze_calib_result"))

    # ---- YOLO objects ----
    def mod_objects(self, msg):
        now = time.time()
        if msg.get("exact") or not hasattr(self, "obj_seen"):
            self.obj_seen = {}  # staff demo checkboxes set the objects exactly, without the hold
        for cls, n in (msg.get("counts") or {}).items():
            self.obj_seen[cls] = (now, n)
        for cls in [c for c, (t, _) in self.obj_seen.items() if now - t >= OBJECT_HOLD_S]:
            del self.obj_seen[cls]
        counts = {cls: n for cls, (t, n) in self.obj_seen.items()}
        if counts != self.env["objects"]:
            self.env["objects"] = counts
            self.scenario.on_objects(counts)
            self.recompute()
        self.broadcast({"type": "objects", "objects": msg.get("objects", [])[:12], "counts": counts})

    # ---- $1 actions (skeleton + objects) ----
    def mod_action(self, msg):
        name, src = msg.get("name"), msg.get("source", "skeleton")
        if not name or name == "unknown":
            return
        busy = max(getattr(self, "last_hand_ui", 0), self.env.get("last_ui") or 0)
        if src == "skeleton" and not msg.get("demo") and time.time() - busy < HAND_IN_USE_S:
            print(f"[hub] action (skeleton): {name} ignored, the guest is using the tablet")
            return
        self.env["action"], self.env["action_t"] = name, time.time()
        meaning = (OBJECT_ACTIONS if src == "object" else SKELETON_ACTIONS).get(name, "")
        print(f"[hub] action ({src}): {name} {msg.get('score', 0):.2f} -> {meaning}")
        if (src == "skeleton" and name == "wave") or (src == "object" and name == "shake"):
            user = self.active_user()
            self.db.add_assist(self.table, (user["name"] if user else "Guest") + f" ({name})")
            self.broadcast({"type": "staff_alert", "text": f"Table {self.table} waved for help"}, to=self.staff_clients())
            self.push_staff()
        if src == "object" and name == "lift":
            feat = (self.context or {}).get("featured") or ["m1"]
            self.env["ar_item"] = feat[0]
        self.broadcast({"type": "action", "source": src, "name": name, "score": msg.get("score"),
                        "meaning": meaning, "object": msg.get("object")})
        self.recompute()

    # ================================================================ AR (Unity) server
    def ar_server(self):
        port = self.cfg["hub"].get("ar_port", 5000)
        srv = socket.socket()
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            srv.bind(("0.0.0.0", port))
        except OSError as e:
            print(f"[hub] AR port {port} unavailable: {e}")
            return
        srv.listen(5)
        print(f"[hub] AR server for Unity on tcp://0.0.0.0:{port}")
        while True:
            conn, addr = srv.accept()
            print(f"[hub] Unity AR client connected {addr}")
            self.ar_clients.append(conn)
            self.ar_last = None
            self.push_ar((self.context or {}).get("adaptive", {}).get("ar_item") or "m1", force=True)
            threading.Thread(target=self._ar_reader, args=(conn,), daemon=True).start()

    def _ar_reader(self, conn):
        try:
            while conn.recv(1024):
                pass  # Unity may send "hello"/"ok"; nothing to do
        except OSError:
            pass
        if conn in self.ar_clients:
            self.ar_clients.remove(conn)
        print("[hub] Unity AR client left")

    def ar_payload(self, item_id):
        it = next((i for i in self.menu["items"] if i["id"] == item_id), None)
        if not it:
            return None
        ctx = self.context or {}
        why = "You looked at it" if ctx.get("adaptive", {}).get("gaze_item") == item_id else \
            ("Recommended for you" if ctx.get("user") else "Popular right now")
        if ctx.get("emotion") == "happy":
            why = "A treat for a happy table"
        return {"type": "ar_show", "item_id": it["id"], "name": it["name"], "price": it["price"],
                "currency": "EGP", "model": it.get("ar_model") or "plate", "why": why,
                "emotion": ctx.get("emotion")}

    def push_ar(self, item_id, force=False):
        if not item_id:
            return
        msg = self.ar_payload(item_id)
        if not msg or (msg == self.ar_last and not force):
            return
        self.ar_last = msg
        data = encode(msg)
        for c in list(self.ar_clients):
            try:
                c.sendall(data)
            except OSError:
                self.ar_clients.remove(c)
        self.broadcast({"type": "ar_status", "item_id": item_id, "unity": len(self.ar_clients), "payload": msg})

    # ================================================================ gaze CSV (same x, y format as labs/data-6.csv)
    def open_gaze_file(self, name):
        self.close_gaze_file()
        os.makedirs(GAZE_DIR, exist_ok=True)
        path = os.path.join(GAZE_DIR, name + ".csv")
        self.gaze_file = (open(path, "a", newline="", encoding="utf-8"), path)
        return path

    def write_gaze(self, px):
        if not self.gaze_file:
            self.open_gaze_file(self.scenario.session or datetime.now().strftime("session-%y%m%d-%H%M%S"))
        self.gaze_file[0].write(f"{px[0]}, {px[1]}\n")

    def close_gaze_file(self):
        if self.gaze_file:
            self.gaze_file[0].close()
            self.gaze_file = None

    # ================================================================ customer UI messages
    def ui_screen(self, client, msg):
        self.env["last_ui"] = time.time()
        if self.scenario_of(client.table).on_screen(msg.get("screen"), self.active_user()):
            self.recompute()

    def ui_screen_size(self, client, msg):
        self.screen_px = (int(msg.get("w") or 1920), int(msg.get("h") or 1080))

    def ui_activity(self, client, msg):
        self.env["last_ui"] = time.time()
        if msg.get("input_mode"):
            self.env["input_mode"] = msg["input_mode"]

    def ui_viewing(self, client, msg):
        self.env["viewing_item"] = msg.get("item_id")
        self.env["last_ui"] = time.time()
        if msg.get("item_id"):
            self.env["ar_item"] = msg["item_id"]  # opening a dish shows it in AR
        self.recompute()

    def ui_gaze_dwell(self, client, msg):
        item, ms = msg.get("item_id"), int(msg.get("ms") or 0)
        if not item:
            return
        self.db.add_attention(item, ms)
        self.env["gaze_interest"][item] = time.time()
        if ms >= self.cfg["gaze"]["dwell_ms"]:
            self.env["gaze_item"], self.env["gaze_item_t"] = item, time.time()
        self.recompute()

    def ui_ar_show(self, client, msg):
        self.env["ar_item"] = msg.get("item_id")
        self.recompute()
        self.push_ar(msg.get("item_id"), force=True)
        if not self.ar_clients:
            client.send_json({"type": "toast", "text": "The AR app isn't connected. Start the Unity project (ar_unity) or open ar.html.", "kind": "warn"})

    def _need_user(self):
        u = self.active_user()
        if not u:
            raise ValueError("Sign in first (phone or Face ID) to use your profile.")
        return u

    def ui_toggle_favorite(self, client, msg):
        u = self._need_user()
        on = self.db.toggle_favorite(u["id"], msg.get("item_id"))
        client.send_json({"type": "toast", "text": "Saved to your favourites" if on else "Removed from favourites", "kind": "ok"})
        self.recompute(force=True)

    def ui_update_profile(self, client, msg):
        u = self._need_user()
        self.db.update_profile(u["id"], msg.get("fields", {}))
        client.send_json({"type": "toast", "text": "Your preferences are saved.", "kind": "ok"})
        self.recompute(force=True)
        self.push_staff()

    def ui_profile(self, client, msg):
        u = self._need_user()
        client.send_json({"type": "profile", "user": self.db.user(u["id"]), "saved": self.db.saved_orders(u["id"])})

    def ui_save_order(self, client, msg):
        u = self._need_user()
        self.db.save_order(u["id"], msg.get("name"), msg.get("items", []))
        client.send_json({"type": "toast", "text": "Order saved. Find it under My profile.", "kind": "ok"})
        self.ui_profile(client, msg)

    def ui_rename_saved_order(self, client, msg):
        u = self._need_user()
        self.db.rename_saved_order(u["id"], int(msg["id"]), msg.get("name"))
        self.ui_profile(client, msg)

    def ui_delete_saved_order(self, client, msg):
        u = self._need_user()
        self.db.delete_saved_order(u["id"], int(msg["id"]))
        self.ui_profile(client, msg)

    def ui_delete_account(self, client, msg):
        u = self._need_user()
        self.db.delete_account(u["id"])
        self.send_module("face", {"type": "face_forget", "user_id": u["id"], "label": u.get("face_label")})
        self.user, self.env["user_source"] = None, None
        client.send_json({"type": "toast", "text": "Your account and face data were deleted.", "kind": "ok"})
        self.broadcast({"type": "reset_session"})
        self.recompute(force=True)
        self.push_staff()

    def ui_face_enroll(self, client, msg):
        u = self._need_user()
        label = u.get("face_label") or u["name"]
        if not self.send_module("face", {"type": "face_enroll", "user_id": u["id"], "label": label, "samples": 20}):
            raise ValueError("The face service isn't running. Start it with: python run_all.py --face")
        client.send_json({"type": "face_enroll_progress", "n": 0, "of": 20, "text": "Look at the camera…"})

    def ui_gaze_calibrate(self, client, msg):
        """Calibration screen -> gaze service. phase: start | point | stop | train"""
        u = self.active_user()
        out = dict(msg, type="gaze_calib", user=(u or {}).get("face_label") or (u or {}).get("name") or "guest")
        if not self.send_module("gaze", out):
            raise ValueError("The gaze service isn't running. Start it with: python run_all.py --gaze")

    # ---- demo controls for the new sensors (Context panel) ----
    def ui_demo_set_emotion(self, client, msg):
        self.mod_emotion({"emotion": msg.get("emotion") or None, "conf": 0.9, "face": bool(msg.get("emotion"))})

    def ui_demo_set_objects(self, client, msg):
        self.mod_objects({"counts": {o: 1 for o in msg.get("objects", [])}, "objects": [], "exact": True})

    def ui_demo_action(self, client, msg):
        self.mod_action({"source": msg.get("source", "skeleton"), "name": msg.get("name"), "score": 1.0, "demo": True})

    def ui_demo_gaze_item(self, client, msg):
        self.ui_gaze_dwell(client, {"item_id": msg.get("item_id"), "ms": 2000})
        self.env["gaze_item_t"] = time.time() + 11  # demo: keep the highlight ~15 s (live gaze refreshes it continuously)
        self.recompute()

    # ================================================================ experiments
    def ui_exp_register(self, client, msg):
        p = self.db.exp_add_participant(msg.get("pid"), msg.get("conditions", []), msg.get("info", {}))
        client.send_json({"type": "exp_registered", "participant": p})
        self.push_staff()

    def ui_exp_start_trial(self, client, msg):
        t = time.time()
        tid = self.db.exp_start_trial(msg["pid"], msg["condition"], msg["task_id"], msg.get("task_text", ""), t)
        self.exp = {"pid": msg["pid"], "condition": msg["condition"], "task_id": msg["task_id"], "trial_id": tid}
        path = self.open_gaze_file(f"{msg['pid']}_{msg['condition']}_{msg['task_id']}")
        self.exp["gaze_file"] = os.path.relpath(path, ROOT)
        self.db.exp_event(tid, msg["pid"], msg["condition"], t, "start", msg.get("task_text", ""))
        client.send_json({"type": "exp_trial_started", "trial_id": tid, "t": t})
        self.recompute()

    def ui_exp_event(self, client, msg):
        if self.exp:
            self.db.exp_event(self.exp["trial_id"], self.exp["pid"], self.exp["condition"], time.time(),
                              msg.get("kind", ""), json.dumps(msg.get("detail", ""))[:400])

    def ui_exp_end_trial(self, client, msg):
        if not self.exp:
            raise ValueError("No trial is running.")
        t = time.time()
        tr = self.db.exp_end_trial(self.exp["trial_id"], t, msg.get("success"), int(msg.get("errors", 0)),
                                   int(msg.get("recog_failures", 0)), int(msg.get("actions", 0)), self.exp.get("gaze_file"))
        self.db.exp_event(self.exp["trial_id"], self.exp["pid"], self.exp["condition"], t, "end",
                          "success" if msg.get("success") else "failed/skipped")
        self.close_gaze_file()
        self.exp = None
        client.send_json({"type": "exp_trial_ended", "trial": tr})
        self.recompute()
        self.push_staff()

    def ui_exp_questionnaire(self, client, msg):
        self.db.exp_questionnaire(msg["pid"], msg["condition"], msg["instrument"], msg.get("answers", {}))
        client.send_json({"type": "toast", "text": f"{msg['instrument'].upper()} saved", "kind": "ok"})
        self.push_staff()

    def ui_exp_abort(self, client, msg):
        if self.exp:
            self.ui_exp_end_trial(client, {"success": False})

    # ================================================================ staff
    def on_phase4_staff(self, client, t, msg, staff):
        who = staff["username"]
        if t == "staff_content_create":
            c = self.db.create_content(msg.get("row", {}), who)
            client.send_json({"type": "staff_saved", "text": f"Created “{c['title']}”", "id": c["id"]})
        elif t == "staff_content_update":
            c = self.db.update_content(int(msg["id"]), msg.get("row", {}), who)
            client.send_json({"type": "staff_saved", "text": f"Saved “{c['title']}”", "id": c["id"]})
        elif t == "staff_content_delete":
            c = self.db.delete_content(int(msg["id"]), who)
            client.send_json({"type": "staff_saved", "text": f"Deleted “{c['title']}”", "undo": c})
        elif t == "staff_content_preview":
            client.send_json({"type": "staff_preview", "preview": self.content_preview(msg.get("row", {}))})
            return
        elif t == "staff_reset_attention":
            self.db.reset_attention()
            self.gaze_recent = []
            self.db.audit(who, "reset gaze attention")
        elif t == "staff_set_ar_model":
            self.db.x("UPDATE items SET ar_model=? WHERE id=?", (msg.get("model") or None, msg["item_id"]))
            self.db.audit(who, "ar model", f"{msg['item_id']} -> {msg.get('model')}")
            self.reload_menu()
        else:
            return
        if t.startswith("staff_content_"):
            self.contents = self.db.contents()
            self.recompute(force=True)  # every tablet updates live

    def content_preview(self, row):
        """'Who will see this': which known customers (and guests) match the person-related conditions,
        and a plain-language list of the situational conditions."""
        cond = {k: v for k, v in (row.get("conditions") or {}).items() if v not in (None, "", [])}
        person_keys = {"user_ids", "age_group", "diet", "language", "identified"}
        from hub.adaptive import _match
        people = []
        for u in self.db.all_users() + [None]:
            facts = {"user_ids": (u or {}).get("id"), "age_group": (u or {}).get("age_group", "adult"),
                     "diet": (u or {}).get("diet", []), "language": (u or {}).get("language", "en"), "identified": bool(u)}
            ok, _ = _match({k: v for k, v in cond.items() if k in person_keys}, facts)
            if ok:
                people.append(u["name"] if u else "Guests (not signed in)")
        words = {
            "meal_period": "during {}", "emotion": "when the guest looks {}", "gaze_interest": "after looking at {}",
            "presence": "when someone is present = {}", "beacon": "inside the restaurant (beacon) = {}",
            "weekday": "on weekdays {} (0 = Monday)", "objects_present": "when YOLO sees {}",
            "objects_absent": "when YOLO does not see {}", "scenario_stage": "at scenario stage {}", "action": "after the action {}",
        }
        situ = [words[k].format(", ".join(map(str, v)) if isinstance(v, list) else v) for k, v in cond.items() if k in words]
        live = False
        if self.context:
            from hub.adaptive import select_content
            fake = dict(row, id=0, active=True, item_ids=row.get("item_ids") or [], conditions=cond,
                        priority=int(row.get("priority") or 0), image=None, ar_model=row.get("ar_model"))
            env_facts = {"meal_period": self.context["meal_period"], "emotion": self.env.get("emotion"),
                         "user_ids": (self.context.get("user") or {}).get("id"),
                         "age_group": (self.context.get("user") or {}).get("age_group", "adult"),
                         "diet": (self.context.get("user") or {}).get("diet", []), "language": self.context["language"],
                         "identified": bool(self.context.get("user")), "gaze_interest": self.context.get("gaze_interest", []),
                         "presence": self.context["person_present"], "beacon": self.context["games_unlocked"],
                         "weekday": datetime.now().weekday(), "objects_present": self.env["objects"],
                         "objects_absent": self.env["objects"], "scenario_stage": self.scenario.stage,
                         "action": self.env.get("action")}
            live = bool(select_content([fake], env_facts))
        return {"people": people, "situations": situ or ["at any time"], "live_now": live}
