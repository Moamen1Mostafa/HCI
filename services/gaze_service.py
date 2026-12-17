"""
Gaze tracking service (rubric item 8) — calibrate, TRAIN, then stream gaze to the tablet.

Run:  python -m services.gaze_service            (run_all.py --gaze)

Calibration (started from the tablet: Context panel -> Calibrate gaze, see web/gaze.js):
  hub -> {"type":"gaze_calib","phase":"start","w":1920,"h":1080,"user":"Omar"}
  hub -> {"type":"gaze_calib","phase":"point","x":0.28,"y":0.36}   # dot shown: record samples
  hub -> {"type":"gaze_calib","phase":"point_end"}                   # dot gone: stop recording
  hub -> {"type":"gaze_calib","phase":"train"}
  this service trains ridge + CNN on the samples, holds out 4 calibration POINTS to measure the
  error in pixels / degrees, keeps the better model, saves it to models/gaze_<user>.pkl and replies
  {"type":"gaze_calib_result","ok":true,"error_px":..,"error_deg":..,"model":"cnn","samples":..}
Live: {"type":"gaze","x":0.41,"y":0.62,"on_screen":true,"face":true} about 20 times a second.
The hub writes every point to experiments/gaze/*.csv as "x, y" pixels (same format as labs/data-6.csv).
Calibration samples are kept in datasets/gaze/ so a general model can be trained on everyone's data.
"""
import argparse
import os
import pickle
import threading
import time

import cv2
import numpy as np

from common.frames import FrameSource
from common.protocol import ROOT, HubClient, load_config
from services.gaze_model import CNNGaze, RidgeGaze, evaluate, features, make_mesh
from training.metrics import save_metrics

MODELS = os.path.join(ROOT, "models")
DATA = os.path.join(ROOT, "datasets", "gaze")


class GazeService:
    def __init__(self, args):
        self.cfg = load_config()["gaze"]
        self.args = args
        self.hub = HubClient("gaze", on_message=self.on_hub)
        self.mesh = make_mesh()
        self.lock = threading.Lock()
        self.calib = None       # {"w","h","user","samples":[], "target": (x,y)|None, "pid": int}
        self.model, self.model_info = None, None
        self.smooth = None
        self.load(os.path.join(MODELS, "gaze_latest.pkl"))

    def load(self, path):
        if os.path.exists(path):
            d = pickle.load(open(path, "rb"))
            self.model, self.model_info = d["model"], d["info"]
            print(f"[gaze] model loaded: {self.model_info}")
            return True
        print("[gaze] no gaze model yet — calibrate from the tablet (Context panel -> Calibrate gaze)")
        return False

    # ---------------------------------------------------------------- hub commands
    def on_hub(self, msg):
        if msg.get("type") != "gaze_calib":
            return
        ph = msg.get("phase")
        with self.lock:
            if ph == "start":
                self.calib = {"w": msg.get("w", 1920), "h": msg.get("h", 1080), "user": msg.get("user", "guest"),
                              "samples": [], "target": None, "pid": -1}
                print(f"[gaze] calibration started for {self.calib['user']}")
            elif ph == "point" and self.calib:
                self.calib["pid"] += 1
                self.calib["target"] = (float(msg["x"]), float(msg["y"]))
            elif ph == "point_end" and self.calib:
                self.calib["target"] = None
                self.hub.send({"type": "gaze_calib_status", "text": f"{len(self.calib['samples'])} eye samples so far…"})
            elif ph == "stop":
                self.calib = None
            elif ph == "train" and self.calib:
                c, self.calib = self.calib, None
                threading.Thread(target=self.train, args=(c,), daemon=True).start()
                # wait: switch to user's model if it exists
            elif ph == "load":
                self.load(os.path.join(MODELS, f"gaze_{msg.get('user', 'guest')}.pkl"))

    def train(self, c):
        s = c["samples"]
        if len(s) < 60:
            self.hub.send({"type": "gaze_calib_result", "ok": False, "text": f"only {len(s)} eye samples — is your face visible and lit?"})
            return
        self.hub.send({"type": "gaze_calib_status", "text": f"Training on {len(s)} samples…"})
        cm_per_px = self.cfg.get("screen_width_cm", 34.5) / c["w"]
        best, scores = evaluate(s, (c["w"], c["h"]), cm_per_px, self.cfg.get("distance_cm", 60))
        M = CNNGaze() if best == "cnn" else RidgeGaze()
        arr = lambda k: np.array([x[k] for x in s])
        M.fit(arr(0), arr(1), arr(2))  # final model on ALL calibration samples
        info = {"user": c["user"], "model": best, "samples": len(s), "points": len({x[3] for x in s}),
                "trained": time.strftime("%Y-%m-%d %H:%M"), "screen": [c["w"], c["h"]], **scores[best], "all": scores}
        os.makedirs(DATA, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        np.savez_compressed(os.path.join(DATA, f"{c['user']}_{stamp}.npz"), eyes=arr(0), geo=arr(1), xy=arr(2), pid=arr(3),
                            screen=np.array([c["w"], c["h"]]))
        for name in (f"gaze_{c['user']}.pkl", "gaze_latest.pkl"):
            pickle.dump({"model": M, "info": info}, open(os.path.join(MODELS, name), "wb"))
        save_metrics(f"gaze_{c['user']}_{stamp}", info)
        self.model, self.model_info, self.smooth = M, info, None
        print(f"[gaze] trained: {scores}")
        self.hub.send({"type": "gaze_calib_result", "ok": True, "error_px": scores[best]["error_px"],
                       "error_deg": scores[best]["error_deg"], "model": best, "samples": len(s),
                       "summary": f"{best} {scores[best]['error_px']} px ({scores[best]['error_deg']}°) vs " +
                                  ", ".join(f"{k} {v['error_px']} px" for k, v in scores.items())})

    # ---------------------------------------------------------------- main loop
    def run(self):
        src = FrameSource(camera=self.args.camera, name="gaze")
        t_sent = 0
        while True:
            ok, frame = src.read()
            if not ok:
                continue
            frame = cv2.flip(frame, 1)
            f = features(self.mesh, frame)
            now = time.time()
            with self.lock:
                c = self.calib
                if c and c["target"] and f is not None:
                    c["samples"].append((f[0], f[1], c["target"], c["pid"]))
            pred = None
            if f is not None and self.model is not None and not c:
                p = self.model.predict(f[0][None], f[1][None])[0]
                self.smooth = p if self.smooth is None else self.smooth * 0.65 + p * 0.35
                pred = self.smooth
            if now - t_sent > 0.05 and not c:
                if pred is not None:
                    on = bool(-0.08 <= pred[0] <= 1.08 and -0.08 <= pred[1] <= 1.08)
                    self.hub.send({"type": "gaze", "x": round(float(np.clip(pred[0], 0, 1)), 4),
                                   "y": round(float(np.clip(pred[1], 0, 1)), 4), "on_screen": on, "face": True})
                elif self.model is not None:
                    self.hub.send({"type": "gaze", "x": None, "y": None, "on_screen": False, "face": f is not None})
                t_sent = now
            if not self.args.headless:
                view = frame.copy()
                if f is not None:
                    view[10:10 + 36, 10:70] = cv2.cvtColor(f[0][0], cv2.COLOR_GRAY2BGR)
                    view[10:10 + 36, 80:140] = cv2.cvtColor(f[0][1], cv2.COLOR_GRAY2BGR)
                txt = "CALIBRATING" if c else (f"model {self.model_info['model']} · {self.model_info['error_px']} px" if self.model_info else "not calibrated")
                cv2.putText(view, txt, (12, 70), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
                if pred is not None:  # mini screen with the gaze point
                    H, W = view.shape[:2]
                    cv2.rectangle(view, (W - 210, H - 130), (W - 10, H - 10), (200, 200, 200), 1)
                    cv2.circle(view, (int(W - 210 + 200 * np.clip(pred[0], 0, 1)), int(H - 130 + 120 * np.clip(pred[1], 0, 1))), 6, (53, 76, 165), -1)
                cv2.imshow("Gaze service (Face Mesh + our model)", view)
                if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                    break


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", type=int, default=None)
    ap.add_argument("--headless", action="store_true")
    GazeService(ap.parse_args()).run()
