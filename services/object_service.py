"""
Object detection & tracking service (rubric items 4 + 5-objects).

Run:  python -m services.object_service          (run_all.py --objects)

  webcam -> OUR YOLO11 model (models/yolo_restaurant.pt, trained by training/train_yolo.py)
         -> model.track(..., persist=True)  (ByteTrack keeps the same id for the same object)
         -> to the hub ~10 times a second:
              {"type":"objects","objects":[{"id":3,"cls":"cup","conf":0.81,"cx":0.42,"cy":0.63,"box":[x1,y1,x2,y2]}],
               "counts":{"cup":1}}
  Every track keeps its centre trajectory. When an object moves and then stops, the trajectory is
  classified with $1 (dollarpy) against models/object_action_templates.json:
              {"type":"action","source":"object","name":"circle","object":"cup","score":0.74}
The context engine uses the objects (cup -> refill offer, phone -> games, bowl -> served) and actions.
"""
import argparse
import json
import math
import os
import time

import cv2
from dollarpy import Point, Template

from common.dollar import fast_recognizer
from common.frames import FrameSource
from common.protocol import ROOT, HubClient, load_config

TEMPLATES = os.path.join(ROOT, "models", "object_action_templates.json")
MOVERS = {"cup", "bottle", "cell phone", "menu card", "spoon", "fork", "knife"}  # objects people pick up and move


class ObjectService:
    def __init__(self, args):
        cfg = load_config()["objects"]
        self.cfg = cfg
        self.args = args
        from ultralytics import YOLO
        w = os.path.join(ROOT, cfg["weights"])
        if not os.path.exists(w):
            raise SystemExit(f"{w} not found. Train it: python -m training.train_yolo")
        self.model = YOLO(w)
        # Run YOLO on the GPU (Apple MPS / CUDA) when there is one: about 5x faster than the CPU here
        # (21 vs 116 ms a frame) and it leaves the CPU to hand tracking, so the cursor does not lag.
        import torch
        torch.set_num_threads(2)  # never let YOLO take every CPU core
        dev = cfg.get("device", "auto")
        if dev == "auto":
            dev = "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
        self.device = dev
        print(f"[objects] our YOLO model: {w}  classes: {list(self.model.names.values())}  device: {dev}")
        self.rec = None
        if os.path.exists(TEMPLATES):
            d = json.load(open(TEMPLATES))
            self.rec = fast_recognizer([Template(t["label"], [Point(x, y, 1) for x, y in t["points"]]) for t in d["templates"]])
            print(f"[objects] $1 object-action templates: {len(d['templates'])}")
        self.hub = HubClient("objects")
        self.tracks = {}  # id -> {"cls", "pts": [(t, x, y)], "still_since"}
        self.last_action = 0

    def classify_track(self, tid, tr, now):
        pts = [(x, y) for _, x, y in tr["pts"]]
        if len(pts) < 8 or not self.rec:
            return
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        span = max(max(xs) - min(xs), max(ys) - min(ys))
        path = sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))
        if span < 60 or path < 120 or now - self.last_action < 2.5:
            return
        name, score = self.rec.recognize([Point(x, y, 1) for x, y in pts])
        if name == "lift" and ys[-1] > ys[0]:
            name = None  # moved down, not lifted ($P ignores direction, so we check it)
        if name and score >= self.args.min_score:
            self.last_action = now
            print(f"[objects] action {name} with {tr['cls']} (score {score:.2f})")
            self.hub.send({"type": "action", "source": "object", "name": name, "object": tr["cls"], "score": round(score, 3)})

    def run(self):
        src = FrameSource(camera=self.args.camera, name="objects")
        period, t_last = 1.0 / self.cfg["rate_hz"], 0
        while True:
            ok, frame = src.read()
            if not ok:
                continue
            now = time.time()
            if now - t_last < period:
                continue
            t_last = now
            frame = cv2.flip(frame, 1)
            res = self.model.track(frame, persist=True, conf=self.cfg["conf"], verbose=False, tracker="bytetrack.yaml", device=self.device)[0]
            H, W = frame.shape[:2]
            objs, counts = [], {}
            boxes = res.boxes
            seen = set()
            for i in range(len(boxes)):
                cls = self.model.names[int(boxes.cls[i])]
                x1, y1, x2, y2 = [float(v) for v in boxes.xyxy[i]]
                tid = int(boxes.id[i]) if boxes.id is not None else -1
                cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
                objs.append({"id": tid, "cls": cls, "conf": round(float(boxes.conf[i]), 2), "cx": round(cx / W, 3), "cy": round(cy / H, 3),
                             "box": [round(x1 / W, 3), round(y1 / H, 3), round(x2 / W, 3), round(y2 / H, 3)]})
                counts[cls] = counts.get(cls, 0) + 1
                if tid >= 0 and cls in MOVERS:
                    seen.add(tid)
                    tr = self.tracks.setdefault(tid, {"cls": cls, "pts": [], "still": now})
                    if tr["pts"] and math.dist(tr["pts"][-1][1:], (cx, cy)) < 6:
                        if now - tr["still"] > 0.5 and len(tr["pts"]) > 1:  # stopped moving: classify the movement
                            self.classify_track(tid, tr, now)
                            tr["pts"] = [tr["pts"][-1]]
                    else:
                        tr["still"] = now
                        tr["pts"].append((now, cx, cy))
                        tr["pts"] = [p for p in tr["pts"] if now - p[0] < 3.0]
            for tid in list(self.tracks):
                if tid not in seen and now - self.tracks[tid]["still"] > 3:
                    del self.tracks[tid]
            self.hub.send({"type": "objects", "objects": objs, "counts": counts})
            if not self.args.headless:
                view = res.plot()
                for tr in self.tracks.values():
                    for (_, ax, ay), (_, bx, by) in zip(tr["pts"], tr["pts"][1:]):
                        cv2.line(view, (int(ax), int(ay)), (int(bx), int(by)), (53, 76, 165), 3)
                cv2.putText(view, "YOLO11 (ours) + ByteTrack + $1 trajectories", (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
                cv2.imshow("Object service", view)
                if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                    break


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", type=int, default=None)
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--min-score", type=float, default=0.2)
    ObjectService(ap.parse_args()).run()
