"""
Live smoke test: talks to a RUNNING hub over all of its sockets.

    python -m hub.hub            (terminal 1)
    python -m tests.smoke_live   (terminal 2)

Checks: tablet WebSocket, staff WebSocket (content CRUD), sensor modules over TCP
(face, emotion, objects, action, gaze) and the Unity AR socket (port 5000).
"""
import base64
import json
import os
import socket
import struct
import sys
import time

from common.protocol import LineReader, encode, load_config
from hub.hub_phase4 import HAND_IN_USE_S

CFG = load_config()
H = CFG["hub"]


class WS:
    """Tiny WebSocket client (masked text frames), enough for testing."""

    def __init__(self):
        self.s = socket.create_connection(("127.0.0.1", H["websocket_port"]), timeout=5)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET / HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.s.recv(1024)
        self.rest = buf.split(b"\r\n\r\n", 1)[1]
        self.msgs = []

    def send(self, obj):
        data = json.dumps(obj).encode()
        mask = os.urandom(4)
        n = len(data)
        head = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n) if n < 65536
                                 else bytes([0x80 | 127]) + struct.pack(">Q", n))
        self.s.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _recv(self, n):
        while len(self.rest) < n:
            self.rest += self.s.recv(65536)
        out, self.rest = self.rest[:n], self.rest[n:]
        return out

    def read(self):
        b1, b2 = self._recv(2)
        n = b2 & 0x7F
        if n == 126:
            n = struct.unpack(">H", self._recv(2))[0]
        elif n == 127:
            n = struct.unpack(">Q", self._recv(8))[0]
        return json.loads(self._recv(n).decode())

    def drain(self):
        """Read and discard everything waiting (keeps the hub from dropping a client that never reads)."""
        self.s.settimeout(0.05)
        try:
            while True:
                self.read()
        except (socket.timeout, TimeoutError):
            pass
        finally:
            self.s.settimeout(5)

    def wait(self, pred, timeout=5.0):
        end = time.time() + timeout
        self.s.settimeout(0.5)
        while time.time() < end:
            try:
                m = self.read()
            except socket.timeout:
                continue
            if pred(m):
                return m
        raise AssertionError("timed out waiting for message")


def module(name):
    s = socket.create_connection(("127.0.0.1", H["module_port"]), timeout=5)
    s.sendall(encode({"type": "hello", "module": name}))
    LineReader(s).read()  # welcome
    return s


def ok(label):
    print(f"  ✓ {label}")


def main():
    print("tablet")
    tab = WS()
    init = tab.wait(lambda m: m["type"] == "init")
    assert init["menu"]["items"]
    ctx = tab.wait(lambda m: m["type"] == "context")["context"]
    assert "content" in ctx and "adaptive" in ctx and "scenario" in ctx
    ok(f"context with {len(ctx['content'])} content rows, scenario={ctx['scenario']['stage']}")

    print("sensors over TCP")
    emo = module("emotion")
    emo.sendall(encode({"type": "emotion", "emotion": "happy", "conf": 0.8, "face": True}))
    tab.wait(lambda m: m["type"] == "context" and m["context"]["emotion"] == "happy")
    ok("emotion -> context")
    obj = module("objects")
    obj.sendall(encode({"type": "objects", "counts": {"cup": 1}, "objects": []}))
    tab.wait(lambda m: m["type"] == "context" and "cup" in m["context"]["objects"])
    ok("YOLO objects -> context")
    act = module("actions")
    # The hub ignores skeleton actions just after the tablet was used (and just after it starts).
    time.sleep(HAND_IN_USE_S + 0.5)
    act.sendall(encode({"type": "action", "source": "skeleton", "name": "wave", "score": 0.7}))
    tab.wait(lambda m: m["type"] == "action" and m["name"] == "wave")
    ok("$1 action -> tablet")
    face = module("face")
    face.sendall(encode({"type": "face_id", "faces": 1, "label": "Omar", "confidence": 0.9}))
    tab.wait(lambda m: m["type"] == "context" and (m["context"]["user"] or {}).get("name") == "Omar")
    ok("face ID -> user Omar")
    gz = module("gaze")
    gz.sendall(encode({"type": "gaze", "x": 0.5, "y": 0.5, "on_screen": True, "face": True}))
    tab.wait(lambda m: m["type"] == "gaze")
    ok("gaze -> tablet")

    print("AR socket (Unity side)")
    ar = socket.create_connection(("127.0.0.1", H["ar_port"]), timeout=5)
    tab.send({"type": "ar_show", "item_id": "d1"})
    r = LineReader(ar)
    for _ in range(5):
        m = r.read()
        if m["item_id"] == "d1":
            break
    assert m["type"] == "ar_show" and m["model"] == "juice", m
    ok(f"Unity receives {m}")

    print("staff content CRUD")
    st = WS()
    st.send({"type": "staff_login", "username": "mona", "pin": "1234"})
    st.wait(lambda m: m["type"] == "staff_login_result" and m["ok"])
    st.send({"type": "staff_content_create", "row": {"title": "SMOKE TEST", "kind": "banner", "conditions": {"emotion": ["happy"]}}})
    cid = st.wait(lambda m: m["type"] == "staff_saved")["id"]
    tab.wait(lambda m: m["type"] == "context" and any(c["title"] == "SMOKE TEST" for c in m["context"]["content"]))
    ok("create -> tablet shows it live")
    st.send({"type": "staff_content_update", "id": cid, "row": {"title": "SMOKE TEST 2"}})
    tab.wait(lambda m: m["type"] == "context" and any(c["title"] == "SMOKE TEST 2" for c in m["context"]["content"]))
    ok("update -> tablet updates live")
    st.send({"type": "staff_content_preview", "row": {"title": "x", "conditions": {"age_group": "child"}}})
    p = st.wait(lambda m: m["type"] == "staff_preview")["preview"]
    assert "Ziad" in p["people"], p
    ok(f"preview: {p['people']}")
    st.send({"type": "staff_content_create", "row": {"title": ""}})
    st.wait(lambda m: m["type"] == "error")
    ok("validation error returned")
    st.send({"type": "staff_content_delete", "id": cid})
    tab.wait(lambda m: m["type"] == "context" and not any(c["title"].startswith("SMOKE") for c in m["context"]["content"]))
    ok("delete -> gone from tablet")
    emo.sendall(encode({"type": "emotion", "emotion": None, "face": False}))
    obj.sendall(encode({"type": "objects", "counts": {}, "objects": []}))
    tab.send({"type": "demo_set_user", "user_id": ""})
    print("ALL OK")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as e:
        print("FAILED:", e)
        sys.exit(1)
