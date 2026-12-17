"""
Headless Chrome check (DevTools protocol): opens pages, reports JavaScript errors
and saves screenshots. Used to test the web UI and to make the report screenshots.

    python -m tools.browser_check http://localhost:8000/?screen=menu out.png [--js "expression"] [--wait 3]
"""
import argparse
import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import urllib.request

CHROME = next((p for p in [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                           r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                           shutil.which("google-chrome") or "", shutil.which("chromium") or ""] if p and os.path.exists(p)), None)


class CDP:
    def __init__(self, ws_url):
        host, path = ws_url[len("ws://"):].split("/", 1)
        h, p = host.split(":")
        self.s = socket.create_connection((h, int(p)), timeout=15)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET /{path} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.s.recv(4096)
        self.rest = buf.split(b"\r\n\r\n", 1)[1]
        self.id, self.events = 0, []

    def _recv(self, n):
        while len(self.rest) < n:
            self.rest += self.s.recv(1 << 20)
        out, self.rest = self.rest[:n], self.rest[n:]
        return out

    def _read(self):
        b1, b2 = self._recv(2)
        n = b2 & 0x7F
        if n == 126:
            n = struct.unpack(">H", self._recv(2))[0]
        elif n == 127:
            n = struct.unpack(">Q", self._recv(8))[0]
        return json.loads(self._recv(n))

    def call(self, method, **params):
        self.id += 1
        data = json.dumps({"id": self.id, "method": method, "params": params}).encode()
        mask = os.urandom(4)
        n = len(data)
        head = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else bytes([0xFE]) + struct.pack(">H", n) if n < 65536
                                 else bytes([0xFF]) + struct.pack(">Q", n))
        self.s.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))
        while True:
            m = self._read()
            if m.get("id") == self.id:
                return m.get("result", m.get("error"))
            self.events.append(m)

    def pump(self, seconds):
        end = time.time() + seconds
        self.s.settimeout(0.2)
        while time.time() < end:
            try:
                self.events.append(self._read())
            except (socket.timeout, TimeoutError):
                pass
        self.s.settimeout(15)


def run(urls, outs, js=None, wait=3.0, size=(1920, 1080)):
    port = 9333
    prof = tempfile.mkdtemp()
    proc = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={port}", f"--user-data-dir={prof}",
                             f"--window-size={size[0]},{size[1]}", "--hide-scrollbars", "--no-first-run",
                             "--remote-allow-origins=*", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json"))
                break
            except OSError:
                time.sleep(0.2)
        page = next(p for p in pages if p["type"] == "page")
        c = CDP(page["webSocketDebuggerUrl"])
        c.call("Runtime.enable"); c.call("Log.enable"); c.call("Page.enable")
        c.call("Emulation.setDeviceMetricsOverride", width=size[0], height=size[1], deviceScaleFactor=1, mobile=False)
        errors = []
        for url, out in zip(urls, outs):
            c.events = []
            c.call("Page.navigate", url=url)
            c.pump(wait)
            if js:
                r = c.call("Runtime.evaluate", expression=js, returnByValue=True, awaitPromise=True)
                print("js:", json.dumps(r.get("result", {}).get("value"), ensure_ascii=False)[:2000])
                c.pump(1.0)
            for e in c.events:
                if e.get("method") == "Runtime.exceptionThrown":
                    d = e["params"]["exceptionDetails"]
                    errors.append(f"{url}: {d.get('exception', {}).get('description', d.get('text'))} @line {d.get('lineNumber')}")
                if e.get("method") == "Runtime.consoleAPICalled" and e["params"]["type"] == "error":
                    errors.append(f"{url}: console.error {[a.get('value') for a in e['params']['args']]}")
            if out:
                img = c.call("Page.captureScreenshot", format="png")
                os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
                open(out, "wb").write(base64.b64decode(img["data"]))
                print("saved", out)
        print("JS errors:" if errors else "no JS errors", *errors, sep="\n  ")
        return errors
    finally:
        proc.terminate()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("pairs", nargs="+", help="url out.png [url out.png ...]  (out may be '-')")
    ap.add_argument("--js")
    ap.add_argument("--wait", type=float, default=3.0)
    a = ap.parse_args()
    urls, outs = a.pairs[0::2], [None if o == "-" else o for o in a.pairs[1::2]]
    run(urls, outs, a.js, a.wait)
