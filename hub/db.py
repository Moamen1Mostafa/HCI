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

Phase IV tables
  context_content     staff-managed content shown when its context conditions match (CRUD)
  scenario_log        every context/scenario transition with a timestamp
  saved_orders        customers' own saved orders (customer CRUD)
  attention           gaze dwell time per dish (feeds "dishes with attention move up")
  exp_participants    experiment participants + counterbalanced condition order
  exp_trials          one row per task attempt (time, errors, recognition failures, actions)
  exp_events          every logged interaction during a trial
  exp_questionnaires  SUS / UES-SF / satisfaction answers per condition
  exp_emotions        emotion timeline during trials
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
CREATE TABLE IF NOT EXISTS context_content (
  id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT, kind TEXT DEFAULT 'banner',
  image TEXT, ar_model TEXT, item_ids TEXT DEFAULT '[]', conditions TEXT DEFAULT '{}',
  priority INTEGER DEFAULT 0, active INTEGER DEFAULT 1, start_date TEXT, end_date TEXT,
  created TEXT, updated TEXT, updated_by TEXT);
CREATE TABLE IF NOT EXISTS scenario_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, stage TEXT, event TEXT, detail TEXT, t REAL, created TEXT);
CREATE TABLE IF NOT EXISTS saved_orders (
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, name TEXT, items TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS attention (item_id TEXT PRIMARY KEY, dwell_ms INTEGER DEFAULT 0, looks INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS exp_participants (
  pid TEXT PRIMARY KEY, conditions TEXT, age TEXT, gender TEXT, tech TEXT, consent INTEGER DEFAULT 0, created TEXT);
CREATE TABLE IF NOT EXISTS exp_trials (
  id INTEGER PRIMARY KEY AUTOINCREMENT, pid TEXT, condition TEXT, task_id TEXT, task_text TEXT,
  started REAL, ended REAL, duration_s REAL, success INTEGER, errors INTEGER, recog_failures INTEGER,
  actions INTEGER, gaze_file TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS exp_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, trial_id INTEGER, pid TEXT, condition TEXT, t REAL, kind TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS exp_questionnaires (
  id INTEGER PRIMARY KEY AUTOINCREMENT, pid TEXT, condition TEXT, instrument TEXT, item TEXT, value REAL, created TEXT);
CREATE TABLE IF NOT EXISTS exp_emotions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, pid TEXT, condition TEXT, trial_id INTEGER, t REAL, emotion TEXT, conf REAL);
"""

# columns added in Phase IV to tables that already exist in Phase II databases
MIGRATIONS = [
    "ALTER TABLE users ADD COLUMN face_label TEXT",      # name used by the face-ID model
    "ALTER TABLE users ADD COLUMN face_enrolled TEXT",   # when the face was registered
    "ALTER TABLE items ADD COLUMN ar_model TEXT",        # 3D model shown in AR for this dish
    "ALTER TABLE scenario_log ADD COLUMN table_no TEXT DEFAULT '08'",  # every row before the table picker was Table 08
]
CONTENT_KINDS = ["banner", "offer", "recommendation", "tip", "ar"]
CONDITION_KEYS = ["meal_period", "emotion", "user_ids", "age_group", "diet", "language", "identified",
                  "gaze_interest", "presence", "beacon", "weekday", "objects_present", "objects_absent",
                  "scenario_stage", "action"]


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
        for sql in MIGRATIONS:
            try:
                self.con.execute(sql)
            except sqlite3.OperationalError:
                pass  # column already there
        self.con.commit()
        if fresh:
            self.seed()
            print(f"[db] created {path} with seed data")
        self.seed_phase4()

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
                c.execute("INSERT INTO items(id,cat,name,price,img,detail_img,emoji,badge,periods,tags,descr,ingredients,available,sort) "
                          "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (it["id"], it["cat"], it["name"], it["price"], it.get("img"), it.get("detail_img"),
                           it.get("emoji"), it.get("badge"), json.dumps(it["periods"]), json.dumps(it.get("tags", [])),
                           it.get("desc"), it.get("ingredients"), 0 if it.get("available") is False else 1, i))
            for u in people["users"]:
                c.execute("INSERT INTO users(id,name,mac,language,age_group,diet,favorites,points,created) VALUES(?,?,?,?,?,?,?,?,?)",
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
        self.x("INSERT INTO users(id,name,mac,language,age_group,diet,favorites,points,created) VALUES(?,?,?,?,?,?,?,?,?)",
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

    # ================================================================== PHASE IV
    def seed_phase4(self):
        """Fill the Phase IV tables the first time (also for an existing Phase II database)."""
        if not self.q("SELECT id FROM context_content LIMIT 1"):
            path = os.path.join(ROOT, "data", "context_content.json")
            if os.path.exists(path):
                for row in json.load(open(path, encoding="utf-8"))["content"]:
                    self.create_content(row, "seed")
        ar = {"m1": "burger", "n1": "burger", "k1": "burger", "d1": "juice", "d2": "juice", "d3": "juice",
              "n2": "fries", "ds2": "icecream", "ds1": "cake", "s1": "bowl", "m2": "salad", "m4": "bowl",
              "d4": "coffee", "d5": "coffee", "m3": "chicken", "b3": "pancakes"}
        for item_id, model in ar.items():
            self.x("UPDATE items SET ar_model=? WHERE id=? AND ar_model IS NULL", (model, item_id))

    # ------------------------------------------------------------------ context content (CRUD)
    def _content_row(self, r):
        r["item_ids"] = json.loads(r["item_ids"] or "[]")
        r["conditions"] = json.loads(r["conditions"] or "{}")
        r["active"] = bool(r["active"])
        return r

    def _validate_content(self, row):
        title = (row.get("title") or "").strip()
        if not title:
            raise ValueError("A title is required.")
        if len(title) > 80:
            raise ValueError("Keep the title under 80 characters.")
        kind = row.get("kind") or "banner"
        if kind not in CONTENT_KINDS:
            raise ValueError(f"Kind must be one of {', '.join(CONTENT_KINDS)}.")
        items = row.get("item_ids") or []
        known = {r["id"] for r in self.q("SELECT id FROM items")}
        bad = [i for i in items if i not in known]
        if bad:
            raise ValueError(f"Unknown dish id(s): {', '.join(bad)}")
        if kind in ("offer", "recommendation") and not items:
            raise ValueError("Offers and recommendations need at least one dish.")
        cond = row.get("conditions") or {}
        if not isinstance(cond, dict):
            raise ValueError("Conditions must be an object.")
        unknown = [k for k in cond if k not in CONDITION_KEYS]
        if unknown:
            raise ValueError(f"Unknown condition(s): {', '.join(unknown)}")
        cond = {k: v for k, v in cond.items() if v not in (None, "", [])}
        sd, ed = row.get("start_date") or None, row.get("end_date") or None
        for d in (sd, ed):
            if d:
                try:
                    datetime.fromisoformat(d)
                except ValueError:
                    raise ValueError("Dates must look like 2026-12-31.")
        if sd and ed and sd > ed:
            raise ValueError("The end date is before the start date.")
        try:
            prio = int(row.get("priority") or 0)
        except (TypeError, ValueError):
            raise ValueError("Priority must be a whole number.")
        return (title, (row.get("body") or "").strip()[:300], kind, row.get("image") or None,
                row.get("ar_model") or None, json.dumps(items), json.dumps(cond), max(-100, min(100, prio)),
                1 if row.get("active", True) else 0, sd, ed)

    def contents(self, only_active=False):
        where = "WHERE active=1" if only_active else ""
        return [self._content_row(r) for r in self.q(f"SELECT * FROM context_content {where} ORDER BY priority DESC, id")]

    def content(self, cid):
        r = self.q("SELECT * FROM context_content WHERE id=?", (cid,), one=True)
        return self._content_row(r) if r else None

    def create_content(self, row, who):
        v = self._validate_content(row)
        cid = self.x("INSERT INTO context_content(title,body,kind,image,ar_model,item_ids,conditions,priority,active,"
                     "start_date,end_date,created,updated,updated_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     v + (now(), now(), who))
        if who != "seed":
            self.audit(who, "content create", f"#{cid} {v[0]}")
        return self.content(cid)

    def update_content(self, cid, row, who):
        old = self.content(cid)
        if not old:
            raise ValueError("That content no longer exists.")
        merged = dict(old, **row)
        v = self._validate_content(merged)
        self.x("UPDATE context_content SET title=?,body=?,kind=?,image=?,ar_model=?,item_ids=?,conditions=?,priority=?,"
               "active=?,start_date=?,end_date=?,updated=?,updated_by=? WHERE id=?", v + (now(), who, cid))
        self.audit(who, "content update", f"#{cid} {v[0]}")
        return self.content(cid)

    def delete_content(self, cid, who):
        old = self.content(cid)
        if not old:
            raise ValueError("That content no longer exists.")
        self.x("DELETE FROM context_content WHERE id=?", (cid,))
        self.audit(who, "content delete", f"#{cid} {old['title']}")
        return old

    def audit_log(self, limit=30):
        return self.q("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))

    def all_users(self):
        return [self._user(r) for r in self.q("SELECT * FROM users ORDER BY name")]

    # ------------------------------------------------------------------ scenario
    def log_scenario(self, session_id, stage, event, detail, t, table_no="08"):
        self.x("INSERT INTO scenario_log(session_id,stage,event,detail,t,created,table_no) VALUES(?,?,?,?,?,?,?)",
               (session_id, stage, event, detail, t, now(), table_no))

    def scenario_log_by_table(self, limit=30):
        """The newest `limit` rows of every table, newest first."""
        return self.q("SELECT * FROM (SELECT *, ROW_NUMBER() OVER (PARTITION BY table_no ORDER BY id DESC) AS n "
                      "FROM scenario_log) WHERE n<=? ORDER BY id DESC", (limit,))

    def scenario_log(self, session_id=None, limit=40):
        if session_id:
            return self.q("SELECT * FROM scenario_log WHERE session_id=? ORDER BY id DESC LIMIT ?", (session_id, limit))
        return self.q("SELECT * FROM scenario_log ORDER BY id DESC LIMIT ?", (limit,))

    # ------------------------------------------------------------------ customer CRUD
    def update_profile(self, user_id, fields):
        allowed = {"name", "language", "age_group", "diet"}
        for k, v in fields.items():
            if k not in allowed:
                continue
            if k == "name":
                v = (v or "").strip()
                if not v:
                    raise ValueError("Please enter a name.")
                v = v[:30]
            if k == "language" and v not in ("en", "ar"):
                raise ValueError("Unknown language.")
            if k == "age_group" and v not in ("adult", "child"):
                raise ValueError("Unknown age group.")
            if k == "diet":
                v = json.dumps([d for d in v if d in ("vegetarian",)])
            self.x(f"UPDATE users SET {k}=? WHERE id=?", (v, user_id))
        return self.user(user_id)

    def toggle_favorite(self, user_id, item_id):
        u = self.user(user_id)
        if not u:
            raise ValueError("Sign in to save favourites.")
        if not self.q("SELECT id FROM items WHERE id=?", (item_id,), one=True):
            raise ValueError("Unknown dish.")
        favs = u["favorites"]
        on = item_id not in favs
        favs = favs + [item_id] if on else [f for f in favs if f != item_id]
        self.x("UPDATE users SET favorites=? WHERE id=?", (json.dumps(favs), user_id))
        return on

    def delete_account(self, user_id):
        self.x("DELETE FROM saved_orders WHERE user_id=?", (user_id,))
        self.x("UPDATE orders SET user_id=NULL WHERE user_id=?", (user_id,))
        self.x("DELETE FROM points_ledger WHERE user_id=?", (user_id,))
        self.x("DELETE FROM users WHERE id=?", (user_id,))

    def saved_orders(self, user_id):
        rows = self.q("SELECT * FROM saved_orders WHERE user_id=? ORDER BY id DESC", (user_id,))
        for r in rows:
            r["items"] = json.loads(r["items"])
        return rows

    def save_order(self, user_id, name, lines):
        name = (name or "").strip()[:40] or "My usual"
        lines = [{"id": l["id"], "qty": max(1, min(20, int(l.get("qty", 1))))} for l in lines if l.get("id")]
        if not lines:
            raise ValueError("Add something to your order before saving it.")
        if len(self.saved_orders(user_id)) >= 10:
            raise ValueError("You can keep up to 10 saved orders. Delete one first.")
        return self.x("INSERT INTO saved_orders(user_id,name,items,created) VALUES(?,?,?,?)",
                      (user_id, name, json.dumps(lines), now()))

    def rename_saved_order(self, user_id, sid, name):
        name = (name or "").strip()[:40]
        if not name:
            raise ValueError("Please enter a name.")
        self.x("UPDATE saved_orders SET name=? WHERE id=? AND user_id=?", (name, sid, user_id))

    def delete_saved_order(self, user_id, sid):
        self.x("DELETE FROM saved_orders WHERE id=? AND user_id=?", (sid, user_id))

    def set_face(self, user_id, label):
        self.x("UPDATE users SET face_label=?, face_enrolled=? WHERE id=?", (label, now(), user_id))

    def user_for_face(self, label):
        """Face label -> user; an enrolled team member without an account gets one (LFW stand-ins never do)."""
        u = self.user_by_face(label)
        if u or not label or label.startswith("lfw_") or label == "unknown":
            return u
        uid = "U" + secrets.token_hex(3).upper()
        self.x("INSERT INTO users(id,name,mac,language,age_group,diet,favorites,points,created,face_label,face_enrolled) "
               "VALUES(?,?,?,?,?,?,?,?,?,?,?)", (uid, label[:30], None, "en", "adult", "[]", "[]", 0, now(), label, now()))
        return self.user(uid)

    def user_by_face(self, label):
        r = self.q("SELECT * FROM users WHERE face_label=? OR lower(name)=lower(?) ORDER BY face_label IS NULL LIMIT 1",
                   (label, label), one=True)
        return self._user(r) if r else None

    # ------------------------------------------------------------------ gaze attention
    def add_attention(self, item_id, ms):
        self.x("INSERT INTO attention(item_id,dwell_ms,looks) VALUES(?,?,1) ON CONFLICT(item_id) "
               "DO UPDATE SET dwell_ms=dwell_ms+excluded.dwell_ms, looks=looks+1", (item_id, int(ms)))

    def attention(self):
        return {r["item_id"]: r for r in self.q("SELECT * FROM attention")}

    def reset_attention(self):
        self.x("DELETE FROM attention")

    # ------------------------------------------------------------------ experiments
    def exp_participant(self, pid):
        r = self.q("SELECT * FROM exp_participants WHERE pid=?", (pid,), one=True)
        if r:
            r["conditions"] = json.loads(r["conditions"])
        return r

    def exp_add_participant(self, pid, conditions, info):
        pid = (pid or "").strip().upper()
        if not pid:
            raise ValueError("Enter a participant ID such as P01.")
        if not info.get("consent"):
            raise ValueError("The participant must give consent before starting.")
        if self.exp_participant(pid):
            return self.exp_participant(pid)
        self.x("INSERT INTO exp_participants VALUES(?,?,?,?,?,?,?)",
               (pid, json.dumps(conditions), info.get("age"), info.get("gender"), info.get("tech"), 1, now()))
        return self.exp_participant(pid)

    def exp_participants(self):
        rows = self.q("SELECT * FROM exp_participants ORDER BY created")
        for r in rows:
            r["conditions"] = json.loads(r["conditions"])
            r["trials"] = self.q("SELECT condition, COUNT(*) n FROM exp_trials WHERE pid=? GROUP BY condition", (r["pid"],))
            r["questionnaires"] = [x["condition"] for x in self.q(
                "SELECT DISTINCT condition FROM exp_questionnaires WHERE pid=?", (r["pid"],))]
        return rows

    def exp_start_trial(self, pid, condition, task_id, task_text, t):
        return self.x("INSERT INTO exp_trials(pid,condition,task_id,task_text,started,created) VALUES(?,?,?,?,?,?)",
                      (pid, condition, task_id, task_text, t, now()))

    def exp_end_trial(self, trial_id, t, success, errors, recog_failures, actions, gaze_file):
        tr = self.q("SELECT * FROM exp_trials WHERE id=?", (trial_id,), one=True)
        if not tr:
            raise ValueError("Unknown trial.")
        self.x("UPDATE exp_trials SET ended=?, duration_s=?, success=?, errors=?, recog_failures=?, actions=?, gaze_file=? "
               "WHERE id=?", (t, round(t - tr["started"], 3), int(bool(success)), errors, recog_failures, actions,
                             gaze_file, trial_id))
        return self.q("SELECT * FROM exp_trials WHERE id=?", (trial_id,), one=True)

    def exp_event(self, trial_id, pid, condition, t, kind, detail):
        self.x("INSERT INTO exp_events(trial_id,pid,condition,t,kind,detail) VALUES(?,?,?,?,?,?)",
               (trial_id, pid, condition, t, kind, detail))

    def exp_questionnaire(self, pid, condition, instrument, answers):
        for item, value in answers.items():
            self.x("INSERT INTO exp_questionnaires(pid,condition,instrument,item,value,created) VALUES(?,?,?,?,?,?)",
                   (pid, condition, instrument, str(item), float(value), now()))

    def exp_emotion(self, pid, condition, trial_id, t, emotion, conf):
        self.x("INSERT INTO exp_emotions(pid,condition,trial_id,t,emotion,conf) VALUES(?,?,?,?,?,?)",
               (pid, condition, trial_id, t, emotion, conf))
