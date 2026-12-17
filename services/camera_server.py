"""
Camera server: owns the webcam and shares frames with every vision service.

Run:  python -m services.camera_server            (run_all.py starts it for you)

Two threads, like Lab 4:
  * capture thread  - reads the camera as fast as it delivers frames and keeps
                      only the newest one (protected by a Lock)
  * accept thread   - every client that connects (gesture, face, emotion, gaze,
                      objects, actions) gets its own sender thread that streams
                      JPEG frames: 4-byte length + bytes
"""
import argparse
import socket
import struct
import threading
import time

import cv2

from common.protocol import load_config


class CameraServer:
    def __init__(self, camera=None):
        cfg = load_config()
        self.c = cfg["camera"]
        self.port = self.c["frame_port"]
        idx = self.c["index"] if camera is None else camera
        self.cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
        if not self.cap.isOpened():
            self.cap = cv2.VideoCapture(idx)
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.c["width"])
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.c["height"])
        if not self.cap.isOpened():
            raise SystemExit(f"[camera] camera {idx} not found (try --camera 1)")
        self.lock = threading.Lock()
        self.jpeg, self.seq = None, 0
        self.clients = 0

    def capture_loop(self):
        q = [int(cv2.IMWRITE_JPEG_QUALITY), self.c["jpeg_quality"]]
        n, t0 = 0, time.time()
        while True:
            ok, frame = self.cap.read()
            if not ok:
                time.sleep(0.05)
                continue
            ok, enc = cv2.imencode(".jpg", frame, q)
            with self.lock:
                self.jpeg, self.seq = enc.tobytes(), self.seq + 1
            n += 1
            if time.time() - t0 > 10:
                print(f"[camera] {n / (time.time() - t0):.1f} fps · {self.clients} client(s)")
                n, t0 = 0, time.time()

    def serve_client(self, conn, addr):
        self.clients += 1
        print(f"[camera] client connected {addr}")
        last = -1
        try:
            while True:
                with self.lock:
                    data, seq = self.jpeg, self.seq
                if data is None or seq == last:
                    time.sleep(0.005)
                    continue
                last = seq
                conn.sendall(struct.pack(">I", len(data)) + data)
        except OSError:
            pass
        finally:
            self.clients -= 1
            conn.close()
            print(f"[camera] client left {addr}")

    def run(self):
        threading.Thread(target=self.capture_loop, daemon=True).start()
        srv = socket.socket()
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", self.port))
        srv.listen(8)
        print(f"[camera] sharing the camera on tcp://127.0.0.1:{self.port}")
        while True:
            conn, addr = srv.accept()
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            threading.Thread(target=self.serve_client, args=(conn, addr), daemon=True).start()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", type=int, default=None)
    try:
        CameraServer(ap.parse_args().camera).run()
    except KeyboardInterrupt:
        pass
