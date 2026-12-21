"""
Camera server: owns the webcam and shares frames with every vision service.

Run:  python -m services.camera_server            (run_all.py starts it for you)

Two threads, like Lab 4:
  * capture thread  - reads the camera as fast as it delivers frames and keeps
                      only the newest one (protected by a Lock)
  * accept thread   - every client that connects (gesture, face, emotion, gaze,
                      objects, actions) gets its own sender thread that streams
                      JPEG frames: 4-byte length + bytes
  * preview thread  - a small HTTP server (MJPEG) on 127.0.0.1:<preview_port> so the
                      tablet can show the customer a live mirror of themself.
                      Frames are only streamed, never stored.
"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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

    def preview_server(self):
        cam = self
        boundary = b"frame"

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if not self.path.startswith("/stream"):
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                last = -1
                try:
                    while True:
                        with cam.lock:
                            data, seq = cam.jpeg, cam.seq
                        if data is None or seq == last:
                            time.sleep(0.03)
                            continue
                        last = seq
                        self.wfile.write(b"--" + boundary + b"\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                         + str(len(data)).encode() + b"\r\n\r\n" + data + b"\r\n")
                        time.sleep(1 / 15)  # 15 fps is plenty for a mirror
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass

        port = self.c.get("preview_port", 5052)
        try:
            httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        except OSError as e:
            print(f"[camera] preview disabled (port {port}: {e})")
            return
        httpd.daemon_threads = True
        print(f"[camera] live preview on http://127.0.0.1:{port}/stream")
        httpd.serve_forever()

    def run(self):
        threading.Thread(target=self.capture_loop, daemon=True).start()
        threading.Thread(target=self.preview_server, daemon=True).start()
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
