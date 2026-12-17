"""
Camera sharing between services.

Windows lets only ONE process open a webcam, but Phase IV has several vision
services (gestures, face ID, emotion, gaze, YOLO, skeleton actions). So one
process, services/camera_server.py, owns the camera and streams frames over a
local TCP socket (port 5051) to every service that asks for them — the same
socket + thread pattern as Lab 4.

Wire format, server -> client, repeated:   4-byte big-endian length + JPEG bytes

FrameSource is what a service uses. It connects to the camera server; if no
server is running it opens the camera itself, so every service still works
on its own:

    src = FrameSource()            # or FrameSource(video="clip.mp4")
    ok, frame = src.read()         # newest frame (BGR, not mirrored)
"""
import socket
import struct
import threading
import time

import cv2
import numpy as np

from common.protocol import load_config


def _recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            return None
        buf += chunk
    return buf


class FrameSource:
    def __init__(self, camera=None, video=None, prefer_server=True, name="service"):
        cfg = load_config()
        self.cam_cfg = cfg["camera"]
        self.host = cfg["hub"]["host"]
        self.name = name
        self.frame = None
        self.frame_id = 0
        self.lock = threading.Lock()
        self.running = True
        self.cap = None
        self.mode = None
        if video is not None:
            self.cap = cv2.VideoCapture(video)
            self.mode = "video"
        elif prefer_server and self._try_server():
            self.mode = "server"
        else:
            idx = self.cam_cfg["index"] if camera is None else camera
            self.cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW) if hasattr(cv2, "CAP_DSHOW") else cv2.VideoCapture(idx)
            if not self.cap.isOpened():
                self.cap = cv2.VideoCapture(idx)
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.cam_cfg["width"])
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.cam_cfg["height"])
            self.mode = "camera"
            threading.Thread(target=self._camera_loop, daemon=True).start()
        print(f"[{name}] frames from: {self.mode}")

    # ---------------------------------------------------------------- server mode
    def _try_server(self):
        try:
            s = socket.create_connection((self.host, self.cam_cfg["frame_port"]), timeout=1.0)
        except OSError:
            return False
        s.settimeout(None)
        self.sock = s
        threading.Thread(target=self._server_loop, daemon=True).start()
        return True

    def _server_loop(self):
        while self.running:
            try:
                head = _recv_exact(self.sock, 4)
                if head is None:
                    raise OSError("closed")
                data = _recv_exact(self.sock, struct.unpack(">I", head)[0])
                if data is None:
                    raise OSError("closed")
                img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
                with self.lock:
                    self.frame, self.frame_id = img, self.frame_id + 1
            except OSError:
                # camera server went away: try to reconnect every 2 s
                self.frame = None
                time.sleep(2)
                if self._reconnect():
                    continue

    def _reconnect(self):
        try:
            self.sock = socket.create_connection((self.host, self.cam_cfg["frame_port"]), timeout=1.0)
            self.sock.settimeout(None)
            print(f"[{self.name}] reconnected to camera server")
            return True
        except OSError:
            return False

    # ---------------------------------------------------------------- camera mode
    def _camera_loop(self):
        while self.running:
            ok, img = self.cap.read()
            if not ok:
                time.sleep(0.05)
                continue
            with self.lock:
                self.frame, self.frame_id = img, self.frame_id + 1

    # ---------------------------------------------------------------- API
    def read(self, wait_new=True, timeout=2.0):
        """Returns (ok, frame). With wait_new, waits for a frame newer than the last one returned."""
        if self.mode == "video":
            return self.cap.read()
        last = getattr(self, "_last_id", -1)
        t0 = time.time()
        while time.time() - t0 < timeout:
            with self.lock:
                if self.frame is not None and (not wait_new or self.frame_id != last):
                    self._last_id = self.frame_id
                    return True, self.frame.copy()
            time.sleep(0.005)
        return False, None

    def opened(self):
        return self.mode == "server" or (self.cap is not None and self.cap.isOpened())

    def release(self):
        self.running = False
        if self.cap is not None:
            self.cap.release()
