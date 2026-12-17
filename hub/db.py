"""
SQLite database for the restaurant (file: data/restaurant.db).

Created and filled automatically on the first run from data/menu.json and
data/users.json. Delete restaurant.db to reset everything to the seed data.

Tables
  users          customers; `mac` = phone Bluetooth address used as the user ID
  beacons        Bluetooth devices that mean "inside the restaurant"
  categories     menu categories
  items          dishes (price, photo, periods, tags, availability)
  orders         one row per submitted order (idem_key prevents duplicates)
  order_items    lines of each order
  points_ledger  every points change (+ on completed orders, - on redemptions)
  rewards        reward catalogue
  redemptions    redeemed rewards with a code for staff
  game_sessions  single-use QR tokens for the phone games
  staff          staff accounts (PIN stored as SHA-256 hash)
  assist         "Call staff" requests
  audit          who changed what (staff actions)
"""
import hashlib
import json
import os
import secrets
import sqlite3
import threading
from datetime import datetime

from common.protocol import ROOT

DB_PATH = os.path.join(ROOT, "data", "restaurant.db")
STATUSES = ["received", "preparing", "ready", "completed", "cancelled"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, mac TEXT UNIQUE, language TEXT DEFAULT 'en',
  age_group TEXT DEFAULT 'adult', diet TEXT DEFAULT '[]', favorites TEXT DEFAULT '[]',
  points INTEGER DEFAULT 0, created TEXT);
CREATE TABLE IF NOT EXISTS beacons (mac TEXT PRIMARY KEY, name TEXT);
CREATE TABLE IF NOT EXISTS categories (
  id TEXT PRIMARY KEY, name TEXT, ar TEXT, emoji TEXT, title TEXT, sub TEXT, sort INTEGER);
CREATE TABLE IF NOT EXISTS items (
  id TEXT PRIMARY KEY, cat TEXT REFERENCES categories(id), name TEXT, price INTEGER, img TEXT,
  detail_img TEXT, emoji TEXT, badge TEXT, periods TEXT, tags TEXT, descr TEXT, ingredients TEXT,
  available INTEGER DEFAULT 1, sort INTEGER);
CREATE TABLE IF NOT EXISTS orders (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ref TEXT, idem_key TEXT UNIQUE, user_id TEXT,
  table_no TEXT, total INTEGER, status TEXT, input_mode TEXT, points_posted INTEGER DEFAULT 0,
  created TEXT, updated TEXT);
CREATE TABLE IF NOT EXISTS order_items (
  order_id INTEGER REFERENCES orders(id), item_id TEXT, name TEXT, qty INTEGER, price INTEGER);
CREATE TABLE IF NOT EXISTS points_ledger (
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, delta INTEGER, reason TEXT, ref TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS rewards (id TEXT PRIMARY KEY, name TEXT, short TEXT, cost INTEGER, emoji TEXT, img TEXT);
CREATE TABLE IF NOT EXISTS redemptions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, reward_id TEXT, code TEXT, created TEXT, used INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS game_sessions (token TEXT PRIMARY KEY, game TEXT, created REAL, used INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS staff (username TEXT PRIMARY KEY, name TEXT, pin_hash TEXT, role TEXT);
CREATE TABLE IF NOT EXISTS assist (
  id INTEGER PRIMARY KEY AUTOINCREMENT, table_no TEXT, user_name TEXT, created TEXT, status TEXT DEFAULT 'open');
CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY AUTOINCREMENT, who TEXT, action TEXT, detail TEXT, created TEXT);
"""


def now():
    return datetime.now().isoformat(timespec="seconds")


def pin_hash(pin):
    return hashlib.sha256(("olive-table:" + pin).encode()).hexdigest()


class DB:
    def __init__(self, path=DB_PATH):
        fresh = not os.path.exists(path)
        self.con = sqlite3.connect(path, check_same_thread=False)
        self.con.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.con.executescript(SCHEMA)
        if fresh:
            self.seed()
            print(f"[db] created {path} with seed data")

    # ------------------------------------------------------------------ helpers
    def q(self, sql, args=(), one=False):
        with self.lock:
            cur = self.con.execute(sql, args)
            rows = [dict(r) for r in cur.fetchall()]
        return (rows[0] if rows else None) if one else rows

    def x(self, sql, args=()):
        with self.lock:
            cur = self.con.execute(sql, args)
            self.con.commit()
            return cur.lastrowid

    def audit(self, who, action, detail=""):
        self.x("INSERT INTO audit(who,action,detail,created) VALUES(?,?,?,?)", (who, action, detail, now()))

    # ------------------------------------------------------------------ seed
    def seed(self):
        menu = json.load(open(os.path.join(ROOT, "data", "menu.json"), encoding="utf-8"))
        people = json.load(open(os.path.join(ROOT, "data", "users.json"), encoding="utf-8"))
        with self.lock:
            c = self.con
            for i, cat in enumerate(menu["categories"]):
                c.execute("INSERT INTO categories VALUES(?,?,?,?,?,?,?)",
                          (cat["id"], cat["name"], cat.get("ar"), cat.get("emoji"), cat.get("title"), cat.get("sub"), i))
            for i, it in enumerate(menu["items"]):
                c.execute("INSERT INTO items VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (it["id"], it["cat"], it["name"], it["price"], it.get("img"), it.get("detail_img"),
                           it.get("emoji"), it.get("badge"), json.dumps(it["periods"]), json.dumps(it.get("tags", [])),
                           it.get("desc"), it.get("ingredients"), 0 if it.get("available") is False else 1, i))
            for u in people["users"]:
                c.execute("INSERT INTO users VALUES(?,?,?,?,?,?,?,?,?)",
                          (u["id"], u["name"], u["mac"].upper(), u.get("language", "en"), u.get("age_group", "adult"),
                           json.dumps(u.get("diet", [])), json.dumps(u.get("favorites", [])), u.get("points", 0), now()))
                if u.get("points"):
                    c.execute("INSERT INTO points_ledger(user_id,delta,reason,ref,created) VALUES(?,?,?,?,?)",
                              (u["id"], u["points"], "Opening balance", "", now()))
            for b in people["beacons"]:
                c.execute("INSERT INTO beacons VALUES(?,?)", (b["mac"].upper(), b["name"]))
            for r in people["rewards"]:
                c.execute("INSERT INTO rewards VALUES(?,?,?,?,?,?)",
                          (r["id"], r["name"], r.get("short"), r["cost"], r.get("emoji"), r.get("img")))
            c.execute("INSERT INTO staff VALUES(?,?,?,?)", ("mona", "Mona Khaled", pin_hash("1234"), "supervisor"))
            c.execute("INSERT INTO staff VALUES(?,?,?,?)", ("admin", "Administrator", pin_hash("0000"), "admin"))
            c.commit()
        # seed one completed past order per user so "Order again" has data
        for u in people["users"]:
            if u.get("last_order"):
                lines = [{"id": i, "qty": 1} for i in u["last_order"]]
                o = self.place_order(f"seed-{u['id']}", u["id"], lines, "touch", "08")
                self.x("UPDATE orders SET status='completed', points_posted=1 WHERE id=?", (o["id"],))

    # ------------------------------------------------------------------ menu
    def menu(self):
        cats = self.q("SELECT * FROM categories ORDER BY sort")
        items = []
        for r in self.q("SELECT * FROM items ORDER BY sort"):
            r["periods"] = json.loads(r["periods"])
            r["tags"] = json.loads(r["tags"])
            r["desc"] = r.pop("descr")
            r["available"] = bool(r["available"])
            items.append(r)
        return {"currency": "EGP", "categories": cats, "items": items}

    def set_available(self, item_id, available, who):
        self.x("UPDATE items SET available=? WHERE id=?", (1 if available else 0, item_id))
        self.audit(who, "availability", f"{item_id} -> {'available' if available else 'unavailable'}")

    def update_item(self, item_id, fields, who):
        allowed = {"name": "name", "price": "price", "desc": "descr", "ingredients": "ingredients", "badge": "badge"}
        for k, v in fields.items():
            if k in allowed:
                if k == "price":
                    v = int(v)
                    if v <= 0:
                        raise ValueError("Price must be positive")
                self.x(f"UPDATE items SET {allowed[k]}=? WHERE id=?", (v, item_id))
        self.audit(who, "edit item", f"{item_id} {fields}")

    # ------------------------------------------------------------------ users
    def _user(self, row):
        if not row:
            return None
        row["diet"] = json.loads(row["diet"])
        row["favorites"] = json.loads(row["favorites"])
        last = self.q("""SELECT oi.item_id FROM order_items oi JOIN orders o ON o.id=oi.order_id
                         WHERE o.user_id=? AND o.status!='cancelled' AND o.id=(SELECT MAX(id) FROM orders
                         WHERE user_id=? AND status!='cancelled')""", (row["id"], row["id"]))
        row["last_order"] = [r["item_id"] for r in last]
        return row

    def users_by_mac(self):
        return {r["mac"]: self._user(r) for r in self.q("SELECT * FROM users WHERE mac IS NOT NULL")}

    def user(self, user_id):
        return self._user(self.q("SELECT * FROM users WHERE id=?", (user_id,), one=True))

    def beacon_macs(self):
        return {r["mac"] for r in self.q("SELECT mac FROM beacons")}

    def create_user(self, name, mac, language="en", diet=None, age_group="adult"):
        name = (name or "").strip()
        if not name:
            raise ValueError("Please enter a name.")
        mac = mac.upper()
        if self.q("SELECT id FROM users WHERE mac=?", (mac,), one=True):
            raise ValueError("This phone is already registered. Use Sign in instead.")
        uid = "U" + secrets.token_hex(3).upper()
        self.x("INSERT INTO users VALUES(?,?,?,?,?,?,?,?,?)",
               (uid, name, mac, language, age_group, json.dumps(diet or []), "[]", 0, now()))
        return self.user(uid)

    # ------------------------------------------------------------------ orders
    def place_order(self, key, user_id, lines, input_mode, table_no):
        existing = self.q("SELECT id FROM orders WHERE idem_key=?", (key,), one=True)
        if existing:  # idempotent: same key -> same order, never a second one
            return dict(self.order(existing["id"]), duplicate=True)
        items = {r["id"]: r for r in self.q("SELECT id,name,price,available FROM items")}
        clean, total = [], 0
        for line in lines:
            it = items.get(line.get("id"))
            qty = int(line.get("qty", 0))
            if not it or qty <= 0:
                continue
            if not it["available"]:
                raise ValueError(f"Sorry, {it['name']} is not available today. Please remove it from your order.")
            clean.append((it["id"], it["name"], min(qty, 20), it["price"]))
            total += it["price"] * min(qty, 20)
        if not clean:
            raise ValueError("Your order is empty.")
        with self.lock:
            n = self.q("SELECT COUNT(*) n FROM orders", one=True)["n"]
            ref = f"OT-{n + 24:03d}"
            oid = self.x("INSERT INTO orders(ref,idem_key,user_id,table_no,total,status,input_mode,created,updated) "
                         "VALUES(?,?,?,?,?,?,?,?,?)", (ref, key, user_id, table_no, total, "received", input_mode, now(), now()))
            for item_id, name, qty, price in clean:
                self.x("INSERT INTO order_items VALUES(?,?,?,?,?)", (oid, item_id, name, qty, price))
        return self.order(oid)

    def order(self, oid):
        o = self.q("SELECT * FROM orders WHERE id=?", (oid,), one=True)
        if o:
            o["items"] = self.q("SELECT item_id id, name, qty, price FROM order_items WHERE order_id=?", (oid,))
            u = self.q("SELECT name FROM users WHERE id=?", (o["user_id"],), one=True) if o["user_id"] else None
            o["user_name"] = u["name"] if u else "Guest"
            o["points_pending"] = o["total"] // 10 if o["user_id"] and not o["points_posted"] else 0
        return o

    def orders(self, include_closed=False, limit=60):
        where = "" if include_closed else "WHERE status NOT IN ('completed','cancelled')"
        return [self.order(r["id"]) for r in self.q(f"SELECT id FROM orders {where} ORDER BY id DESC LIMIT ?", (limit,))]

    def set_status(self, oid, status, who, role):
        if status not in STATUSES:
            raise ValueError("Unknown status")
        o = self.order(oid)
        if not o:
            raise ValueError("Order not found")
        if o["status"] == "completed" and status != "completed" and role != "admin":
            raise ValueError("Only an administrator can reopen a completed order.")
        self.x("UPDATE orders SET status=?, updated=? WHERE id=?", (status, now(), oid))
        self.audit(who, "order status", f"{o['ref']} {o['status']} -> {status}")
        posted = 0
        # Points post ONLY when staff mark the order Completed, and only once (D-06 in the SRS)
        if status == "completed" and o["user_id"] and not o["points_posted"]:
            posted = o["total"] // 10
            self.x("UPDATE orders SET points_posted=1 WHERE id=?", (oid,))
            self.add_points(o["user_id"], posted, f"Order {o['ref']} completed", o["ref"])
        return self.order(oid), posted

    # ------------------------------------------------------------------ points & rewards
    def add_points(self, user_id, delta, reason, ref=""):
        with self.lock:
            self.x("UPDATE users SET points = points + ? WHERE id=?", (delta, user_id))
            self.x("INSERT INTO points_ledger(user_id,delta,reason,ref,created) VALUES(?,?,?,?,?)",
                   (user_id, delta, reason, ref, now()))

    def ledger(self, user_id, limit=6):
        return self.q("SELECT delta, reason, created FROM points_ledger WHERE user_id=? ORDER BY id DESC LIMIT ?",
                      (user_id, limit))

    def rewards(self):
        return self.q("SELECT * FROM rewards ORDER BY cost")

    def redeem(self, user_id, reward_id):
        with self.lock:
            u = self.user(user_id)
            r = self.q("SELECT * FROM rewards WHERE id=?", (reward_id,), one=True)
            if not u or not r:
                raise ValueError("Reward not found.")
            if u["points"] < r["cost"]:
                raise ValueError(f"You need {r['cost'] - u['points']} more points.")
            code = f"RW-{secrets.token_hex(2).upper()}"
            self.add_points(user_id, -r["cost"], f"Redeemed: {r['short'] or r['name']}", code)
            self.x("INSERT INTO redemptions(user_id,reward_id,code,created) VALUES(?,?,?,?)", (user_id, reward_id, code, now()))
        return r, code

    def redemptions(self, limit=20):
        return self.q("""SELECT d.code, d.created, d.used, r.short reward, u.name user FROM redemptions d
                         JOIN rewards r ON r.id=d.reward_id JOIN users u ON u.id=d.user_id ORDER BY d.id DESC LIMIT ?""", (limit,))

    # ------------------------------------------------------------------ games
    def new_game(self, game):
        token = secrets.token_urlsafe(8)
        import time
        self.x("INSERT INTO game_sessions VALUES(?,?,?,0)", (token, game, time.time()))
        return token

    def game(self, token):
        return self.q("SELECT * FROM game_sessions WHERE token=?", (token,), one=True)

    def use_game(self, token):
        self.x("UPDATE game_sessions SET used=1 WHERE token=?", (token,))

    # ------------------------------------------------------------------ staff
    def staff_login(self, username, pin):
        s = self.q("SELECT username,name,role FROM staff WHERE username=? AND pin_hash=?",
                   ((username or "").lower().strip(), pin_hash(pin or "")), one=True)
        if s:
            self.audit(s["username"], "sign in")
        return s

    def add_assist(self, table_no, user_name):
        return self.x("INSERT INTO assist(table_no,user_name,created) VALUES(?,?,?)", (table_no, user_name, now()))

    def assists(self):
        return self.q("SELECT * FROM assist WHERE status!='resolved' ORDER BY id DESC")

    def resolve_assist(self, aid, who):
        self.x("UPDATE assist SET status='resolved' WHERE id=?", (aid,))
        self.audit(who, "assist resolved", str(aid))

    def stats(self):
        today = datetime.now().date().isoformat()
        r = self.q("SELECT COUNT(*) n, COALESCE(SUM(total),0) s FROM orders WHERE created LIKE ? AND status!='cancelled' "
                   "AND idem_key NOT LIKE 'seed-%'", (today + "%",), one=True)
        g = self.q("SELECT COUNT(*) n FROM orders WHERE created LIKE ? AND input_mode='gesture'", (today + "%",), one=True)
        return {"orders_today": r["n"], "sales_today": r["s"], "gesture_orders": g["n"]}
