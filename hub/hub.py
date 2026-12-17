"""
Central hub. Run with:   python -m hub.hub

It opens three sockets:
  * TCP  :5050  - Python modules (gesture_service, bluetooth_service, simulator)
                  send JSON-line events here.
  * WS   :8765  - the tablet UI, the staff dashboard and the phone game page connect here.
  * HTTP :8000  - serves the web pages (index.html, staff.html, game.html).

The hub keeps the live state (who is at the table, presence, beacon), stores
everything permanent in SQLite (hub/db.py), asks the context engine what
content to show, and pushes updates to every connected screen.

    gesture_service ──TCP──┐                    ┌──WS──► tablet (index.html)
                           ├──► hub ── SQLite   ├──WS──► staff (staff.html)
    bluetooth_service ─TCP─┘                    └──WS──► phone (game.html)
"""
import functools
import http.server
import os
import socket
import socketserver
import threading
import time

from common.protocol import ROOT, LineReader, encode, load_config
from hub import context_engine
from hub.db import DB
from hub.websocket import WebSocketServer

TABLE = "08"
GAME_TTL = 300  # seconds a QR code stays valid


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # no packet is actually sent
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def mask(mac):
    return "••:••:••:" + mac[-8:]


class Hub:
    def __init__(self):
        self.cfg = load_config()
        self.db = DB()
        self.menu = self.db.menu()
        self.lock = threading.RLock()

        self.clients = set()       # every WebSocket client
        self.modules = {}          # module name -> last message time

        self.user = None           # customer currently at the table (from Bluetooth / sign in)
        self.user_missed_scans = 0
        self.guest_forced = False  # "Continue as guest" pressed although a phone is near
        self.nearby = []           # last Bluetooth scan
        self.env = {"person": False, "hand": False, "in_restaurant": False, "brightness": None, "hand_size": None}
        self.last_presence_msg = 0
        self.last_someone = time.time()
        self.hour_override = None
        self.context = None
        self.ip = lan_ip()

    # ================================================================ helpers
    def customers(self):
        return [c for c in self.clients if c.alive and getattr(c, "role", "customer") == "customer"]

    def staff_clients(self):
        return [c for c in self.clients if c.alive and getattr(c, "role", "") == "staff"]

    def broadcast(self, msg, to=None):
        for c in (to if to is not None else self.customers()):
            c.send_json(msg)

    def active_user(self):
        if self.guest_forced or not self.user:
            return None
        return self.db.user(self.user["id"])  # always fresh from the database (points etc.)

    def recompute(self, force=False):
        with self.lock:
            ctx = context_engine.compute(self.menu, self.active_user(), self.env, self.cfg, hour_override=self.hour_override)
            ctx["modules"] = {m: (time.time() - t) < 12 for m, t in self.modules.items()}
            ctx["hour_overridden"] = self.hour_override is not None
            ctx["table"] = TABLE
            if ctx["user"]:
                ctx["user"]["ledger"] = self.db.ledger(ctx["user"]["id"])
            changed = force or ctx != self.context
            self.context = ctx
        if changed:
            self.broadcast({"type": "context", "context": ctx})

    def push_staff(self):
        if not self.staff_clients():
            return
        self.broadcast({"type": "staff_data", "orders": self.db.orders(include_closed=True, limit=40),
                        "assists": self.db.assists(), "stats": self.db.stats(), "menu": self.menu,
                        "redemptions": self.db.redemptions(), "nearby": self.nearby_public(),
                        "table_user": self.user["name"] if self.user else None}, to=self.staff_clients())

    def nearby_public(self):
        known = self.db.users_by_mac()
        beacons = self.db.beacon_macs()
        out = []
        for d in self.nearby:
            mac = d["mac"].upper()
            if mac in beacons:
                continue
            u = known.get(mac)
            out.append({"mac": mac, "masked": mask(mac), "name": d.get("name") or "Unnamed device",
                        "rssi": d.get("rssi"), "user": u["name"] if u else None, "user_id": u["id"] if u else None})
        return out

    # ================================================================ modules (TCP)
    def module_server(self):
        hub, port = self, self.cfg["hub"]["module_port"]

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                reader, name = LineReader(self.request), "unknown"
                try:
                    while True:
                        msg = reader.read()
                        if msg is None:
                            break
                        if msg.get("type") == "hello":
                            name = msg.get("module", "unknown")
                            print(f"[hub] module connected: {name}")
                            self.request.sendall(encode({"type": "welcome", "hub": "olive-table"}))
                        hub.modules[name] = time.time()
                        hub.on_module_message(name, msg)
                except (OSError, ValueError):
                    pass
                print(f"[hub] module disconnected: {name}")
                hub.modules.pop(name, None)
                hub.recompute()

        class Server(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True

        print(f"[hub] module server on tcp://0.0.0.0:{port}")
        Server(("0.0.0.0", port), Handler).serve_forever()

    def on_module_message(self, name, msg):
        t = msg.get("type")
        if t == "presence":
            self.last_presence_msg = time.time()
            changed = False
            for k in ("person", "hand", "brightness", "hand_size"):
                if k in msg and msg[k] != self.env.get(k):
                    if k in ("brightness", "hand_size") and self.env.get(k) is not None and msg[k] is not None:
                        if abs(msg[k] - self.env[k]) < (8 if k == "brightness" else 0.03):
                            continue  # ignore tiny changes
                    self.env[k] = msg[k]
                    changed = True
            if self.env["person"] or self.env["hand"]:
                self.last_someone = time.time()
            if changed:
                self.recompute()
        elif t in ("cursor", "click", "gesture", "palm"):
            self.broadcast(msg)  # forwarded straight to the tablet
            if t == "gesture":
                print(f"[hub] gesture: {msg.get('name')} ({msg.get('score', 0):.2f})")
        elif t == "bt_scan":
            self.on_bt_scan(msg.get("devices", []))

    # ================================================================ Bluetooth
    def on_bt_scan(self, devices):
        self.nearby = devices
        macs = {d["mac"].upper(): d for d in devices}
        self.env["in_restaurant"] = bool(self.db.beacon_macs() & set(macs))
        known = self.db.users_by_mac()

        found, best = None, -999
        for mac, u in known.items():
            if mac in macs:
                rssi = macs[mac].get("rssi") if macs[mac].get("rssi") is not None else -60
                if rssi > best:  # the closest registered phone is the person at the table
                    found, best = u, rssi
        if found:
            if not self.user or self.user["id"] != found["id"]:
                print(f"[hub] user identified by Bluetooth: {found['name']} ({found['id']})")
                self.guest_forced = False
                self.broadcast({"type": "toast", "text": f"Welcome back, {found['name']}. We found your phone.", "kind": "ok"})
            self.user, self.user_missed_scans = found, 0
        elif self.user:
            self.user_missed_scans += 1
            if self.user_missed_scans >= self.cfg["bluetooth"]["user_lost_after_scans"]:
                print(f"[hub] {self.user['name']}'s phone is no longer near the table")
                self.user = None
        self.broadcast({"type": "bt_devices", "devices": self.nearby_public()})
        self.recompute()
        self.push_staff()

    # ================================================================ WebSocket
    def on_connect(self, client):
        client.role = "customer"
        self.clients.add(client)
        client.send_json({"type": "init", "menu": self.menu, "rewards": self.db.rewards(),
                          "server_ip": self.ip, "http_port": self.cfg["hub"]["http_port"]})
        client.send_json({"type": "bt_devices", "devices": self.nearby_public()})
        self.recompute(force=True)

    def on_disconnect(self, client):
        self.clients.discard(client)

    def on_message(self, client, msg):
        t = msg.get("type", "")
        try:
            if t.startswith("staff_"):
                return self.on_staff_message(client, msg)
            handler = getattr(self, "ui_" + t, None)
            if handler:
                handler(client, msg)
        except ValueError as e:
            client.send_json({"type": "error", "for": t, "text": str(e)})

    # ---------------- customer actions ----------------
    def ui_place_order(self, client, msg):
        user = self.active_user()
        order = self.db.place_order(msg.get("key"), user["id"] if user else None, msg.get("items", []),
                                    msg.get("input_mode", "touch"), TABLE)
        print(f"[hub] order {order['ref']} EGP {order['total']} by {order['user_name']} ({order['input_mode']})")
        client.send_json({"type": "order_result", "ok": True, "order": order})
        self.push_staff()

    def ui_redeem(self, client, msg):
        user = self.active_user()
        if not user:
            raise ValueError("Sign in with your phone to use rewards.")
        reward, code = self.db.redeem(user["id"], msg.get("reward_id"))
        client.send_json({"type": "redeem_result", "ok": True, "reward": reward, "code": code})
        self.recompute()
        self.push_staff()

    def ui_continue_as_guest(self, client, msg):
        self.guest_forced = True
        self.recompute()

    def ui_sign_in_device(self, client, msg):
        u = self.db.users_by_mac().get((msg.get("mac") or "").upper())
        if not u:
            raise ValueError("This phone isn't registered yet. Create an account instead.")
        self.user, self.guest_forced, self.user_missed_scans = u, False, 0
        self.recompute()

    def ui_register(self, client, msg):
        mac = (msg.get("mac") or "").upper()
        if mac not in {d["mac"].upper() for d in self.nearby}:
            raise ValueError("We can't see that phone any more. Keep Bluetooth on and try again.")
        u = self.db.create_user(msg.get("name"), mac, msg.get("language", "en"),
                                msg.get("diet", []), msg.get("age_group", "adult"))
        print(f"[hub] new account {u['name']} ({u['id']}) linked to phone {mask(mac)}")
        self.user, self.guest_forced = u, False
        client.send_json({"type": "registered", "user": u["name"]})
        self.broadcast({"type": "bt_devices", "devices": self.nearby_public()})
        self.recompute()

    def ui_end_session(self, client, msg):
        self.guest_forced = bool(self.user)  # the phone may still be near: don't re-sign-in instantly
        self.broadcast({"type": "reset_session"})
        self.recompute(force=True)

    def ui_call_staff(self, client, msg):
        user = self.active_user()
        self.db.add_assist(TABLE, user["name"] if user else "Guest")
        client.send_json({"type": "toast", "text": f"A member of staff is on the way to Table {TABLE}.", "kind": "ok"})
        self.broadcast({"type": "staff_alert", "text": f"Table {TABLE} needs help"}, to=self.staff_clients())
        self.push_staff()

    def ui_game_session(self, client, msg):
        token = self.db.new_game(msg.get("game"))
        url = f"http://{self.ip}:{self.cfg['hub']['http_port']}/game.html?t={token}"
        client.send_json({"type": "game_session", "token": token, "url": url, "game": msg.get("game"), "expires_in": GAME_TTL})

    def ui_game_join(self, client, msg):  # sent by the phone page
        client.role = "phone"
        s = self.db.game(msg.get("token"))
        if not s or time.time() - s["created"] > GAME_TTL:
            res = {"ok": False, "code": "expired", "error": "This code has expired. Ask the tablet for a new one."}
        elif s["used"]:
            res = {"ok": False, "code": "used", "error": "This code was already used. Each code works once."}
        elif not self.env["in_restaurant"]:
            res = {"ok": False, "code": "beacon",
                   "error": "We couldn't find the restaurant's Bluetooth beacon, so we can't confirm you're at the table."}
        else:
            self.db.use_game(s["token"])
            res = {"ok": True, "game": s["game"]}
            self.broadcast({"type": "game_connected", "token": s["token"]})
        client.send_json(dict(res, type="game_join_result"))

    # ---------------- demo controls (context panel) ----------------
    def ui_demo_set_hour(self, client, msg):
        self.hour_override = msg.get("hour")
        self.recompute()

    def ui_demo_set_user(self, client, msg):
        self.user = self.db.user(msg.get("user_id")) if msg.get("user_id") else None
        self.guest_forced = False
        self.recompute()

    def ui_demo_set_beacon(self, client, msg):
        self.env["in_restaurant"] = bool(msg.get("on"))
        self.recompute()

    def ui_demo_set_presence(self, client, msg):
        self.env["person"], self.env["hand"] = bool(msg.get("person")), bool(msg.get("hand"))
        if self.env["person"] or self.env["hand"]:
            self.last_someone = time.time()
        self.recompute()

    def ui_demo_set_light(self, client, msg):
        self.env["brightness"] = msg.get("brightness")
        self.recompute()

    # ---------------- staff dashboard ----------------
    def on_staff_message(self, client, msg):
        t = msg["type"]
        if t == "staff_login":
            s = self.db.staff_login(msg.get("username"), msg.get("pin"))
            if not s:
                client.send_json({"type": "staff_login_result", "ok": False, "error": "Wrong username or PIN."})
                return
            client.role, client.staff = "staff", s
            client.send_json({"type": "staff_login_result", "ok": True, "staff": s})
            self.push_staff()
            return
        staff = getattr(client, "staff", None)
        if not staff:
            client.send_json({"type": "error", "text": "Please sign in."})
            return
        who = staff["username"]
        if t == "staff_set_status":
            order, posted = self.db.set_status(int(msg["order_id"]), msg["status"], who, staff["role"])
            self.broadcast({"type": "order_status", "ref": order["ref"], "status": order["status"], "points_posted": posted})
            if posted:
                self.recompute()
        elif t == "staff_set_available":
            self.db.set_available(msg["item_id"], msg["available"], who)
            self.reload_menu()
        elif t == "staff_update_item":
            self.db.update_item(msg["item_id"], msg.get("fields", {}), who)
            self.reload_menu()
        elif t == "staff_resolve_assist":
            self.db.resolve_assist(int(msg["id"]), who)
        self.push_staff()

    def reload_menu(self):
        self.menu = self.db.menu()
        self.broadcast({"type": "menu", "menu": self.menu})
        self.recompute()

    # ================================================================ housekeeping
    def watchdog(self):
        while True:
            time.sleep(1)
            if self.last_presence_msg and time.time() - self.last_presence_msg > 3 and (self.env["person"] or self.env["hand"]):
                self.env["person"] = self.env["hand"] = False  # gesture service stopped
                self.recompute()
            if "gesture" in self.modules and not (self.env["person"] or self.env["hand"]):
                if time.time() - self.last_someone > self.cfg["context"]["absence_reset_s"]:
                    self.last_someone = time.time()
                    self.guest_forced = False
                    self.broadcast({"type": "reset_session"})  # shared device: clear for the next customer
            self.recompute()

    def http_server(self):
        port = self.cfg["hub"]["http_port"]
        handler = functools.partial(QuietHandler, directory=os.path.join(ROOT, "web"))
        srv = http.server.ThreadingHTTPServer(("0.0.0.0", port), handler)
        print(f"[hub] tablet: http://localhost:{port}   staff: http://localhost:{port}/staff.html   "
              f"(phones on Wi-Fi: http://{self.ip}:{port})")
        srv.serve_forever()

    def run(self):
        threading.Thread(target=self.module_server, daemon=True).start()
        threading.Thread(target=self.http_server, daemon=True).start()
        threading.Thread(target=self.watchdog, daemon=True).start()
        WebSocketServer("0.0.0.0", self.cfg["hub"]["websocket_port"],
                        self.on_connect, self.on_message, self.on_disconnect).serve_forever()


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


if __name__ == "__main__":
    try:
        Hub().run()
    except KeyboardInterrupt:
        print("\n[hub] stopped")
