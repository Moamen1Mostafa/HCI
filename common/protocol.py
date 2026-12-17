"""
Shared socket protocol used by every part of the project.

All Python modules (gesture service, bluetooth service, simulator) talk to the
central hub over plain TCP sockets. Each message is one JSON object followed by
a newline ("JSON lines"). This keeps the framing simple: read until '\n',
then json.loads().

    module  --->  {"type": "hello", "module": "gesture"}\n   ---> hub
    module  --->  {"type": "gesture", "name": "circle"}\n    ---> hub
    hub     --->  {"type": "ack"}\n                          ---> module
"""
import json
import os
import socket
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_config():
    with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
        return json.load(f)


def encode(msg: dict) -> bytes:
    return (json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")


class LineReader:
    """Reads newline-terminated JSON messages from a socket."""

    def __init__(self, sock: socket.socket):
        self.sock = sock
        self.buf = b""

    def read(self):
        while b"\n" not in self.buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                return None  # connection closed
            self.buf += chunk
        line, self.buf = self.buf.split(b"\n", 1)
        if not line.strip():
            return self.read()
        return json.loads(line.decode("utf-8"))


class HubClient:
    """
    TCP client used by the services. Reconnects automatically if the hub is
    restarted, so services can be started in any order.
    """

    def __init__(self, module_name, host=None, port=None, on_message=None):
        cfg = load_config()
        self.host = host or cfg["hub"]["host"]
        self.port = port or cfg["hub"]["module_port"]
        self.module = module_name
        self.on_message = on_message
        self.sock = None
        self.lock = threading.Lock()
        self.connected = threading.Event()
        threading.Thread(target=self._connect_loop, daemon=True).start()
        threading.Thread(target=self._heartbeat, daemon=True).start()

    def _heartbeat(self):
        """Lets the hub show quiet services (e.g. gaze before calibration) as online."""
        while True:
            time.sleep(4)
            self.send({"type": "heartbeat"})

    def _connect_loop(self):
        while True:
            try:
                s = socket.create_connection((self.host, self.port), timeout=3)
                s.settimeout(None)
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self.sock = s
                self._raw_send({"type": "hello", "module": self.module})
                self.connected.set()
                print(f"[{self.module}] connected to hub {self.host}:{self.port}")
                reader = LineReader(s)
                while True:
                    msg = reader.read()
                    if msg is None:
                        break
                    if self.on_message:
                        self.on_message(msg)
            except OSError:
                pass
            self.connected.clear()
            self.sock = None
            time.sleep(1.5)

    def _raw_send(self, msg):
        with self.lock:
            self.sock.sendall(encode(msg))

    def send(self, msg: dict):
        """Send a message; silently dropped if the hub is not reachable."""
        if not self.sock:
            return False
        try:
            self._raw_send(msg)
            return True
        except OSError:
            return False
