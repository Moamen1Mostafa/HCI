"""
Skeleton action recognition service (rubric item 5, skeleton part) — Lab 5 method, live.

Run:  python -m services.action_service          (run_all.py --actions)

  webcam -> MediaPipe Holistic -> 12 pose joints (each its own stroke, like getPoints())
         -> sliding 2-second window, checked every 0.5 s
         -> if the hands moved enough: dollarpy against OUR templates (models/har_templates.json,
            built from KTH videos + our recordings by training/train_har_skeleton.py)
         -> the same action twice in a row -> hub
  {"type":"action","source":"skeleton","name":"wave","score":0.31}
Actions: wave = call a waiter, clap = open the games, boxing (push) = back / dismiss.
"""
import argparse
import collections
import json
import os
import time

import cv2
from dollarpy import Point, Template

from common.dollar import fast_recognizer
from common.frames import FrameSource
from common.protocol import ROOT, HubClient, load_config
from services.har_features import JOINTS, frame_joints, make_holistic, motion_energy, to_points

TEMPLATES = os.path.join(ROOT, "models", "har_templates.json")


class ActionService:
    def __init__(self, args):
        self.cfg = load_config()["actions"]
        self.args = args
        if not os.path.exists(TEMPLATES):
            raise SystemExit("models/har_templates.json not found. Train: python -m training.train_har_skeleton")
        d = json.load(open(TEMPLATES))
        self.rec = fast_recognizer([Template(t["label"], [Point(x, y, s) for x, y, s in t["points"]]) for t in d["templates"]])
        self.motion_thr = d.get("motion_threshold", 1.0)
        print(f"[actions] {len(d['templates'])} templates, classes {d['labels']}, motion threshold {self.motion_thr:.2f}")
        self.hub = HubClient("actions")
        self.holistic = make_holistic()

    def run(self):
        src = FrameSource(camera=self.args.camera, name="actions")
        win = collections.deque()
        t_check, last_label, t_sent, shown = 0, None, 0, ("", 0)
        # A movement counts only when the same action is recognised in this many checks in a row
        # (0.5 s apart, i.e. ~1 s of consistent movement): random arm movements rarely stay consistent.
        confirm, streak = self.cfg.get("confirm_windows", 3), 0
        period, t_frame = 1.0 / self.cfg.get("rate_hz", 15), 0  # 15 fps is plenty for 2-second movements
        while True:
            ok, frame = src.read()
            if not ok:
                continue
            now = time.time()
            if now - t_frame < period:
                continue
            t_frame = now
            frame = cv2.flip(frame, 1)
            joints, res = frame_joints(self.holistic, frame)
            win.append((now, joints))
            while win and now - win[0][0] > self.cfg["window_s"]:
                win.popleft()
            if now - t_check >= self.cfg["step_s"] and len(win) > 10:
                t_check = now
                seq = [j for _, j in win]
                energy = motion_energy(seq)
                if energy >= self.motion_thr:
                    name, score = self.rec.recognize(to_points(seq))
                    if name and score >= self.cfg["min_score"]:
                        streak = streak + 1 if name == last_label else 1
                        if streak >= confirm and now - t_sent > 3:
                            print(f"[actions] {name} (score {score:.2f}, motion {energy:.1f})")
                            self.hub.send({"type": "action", "source": "skeleton", "name": name, "score": round(score, 3)})
                            t_sent, shown = now, (name, now)
                        last_label = name
                    else:
                        last_label = None
                else:
                    last_label = None
            if not self.args.headless:
                h, w = frame.shape[:2]
                if joints is not None:
                    for k, (x, y, v) in enumerate(joints):
                        if v > 0.3:
                            cv2.circle(frame, (int(x * w), int(y * h)), 6, (60, 160, 60), -1)
                    for (_, a), (_, b) in zip(list(win)[:-1], list(win)[1:]):
                        if a is not None and b is not None:
                            for j in (4, 5):  # wrist trails
                                cv2.line(frame, (int(a[j, 0] * w), int(a[j, 1] * h)), (int(b[j, 0] * w), int(b[j, 1] * h)), (53, 76, 165), 2)
                if shown[0] and now - shown[1] < 2:
                    cv2.putText(frame, f"$1 action: {shown[0]}", (12, h - 20), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (53, 76, 165), 3)
                cv2.putText(frame, "Holistic joints 11-24 as strokes -> $1", (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
                cv2.imshow("Action service (skeleton + $1)", frame)
                if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                    break


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", type=int, default=None)
    ap.add_argument("--headless", action="store_true")
    ActionService(ap.parse_args()).run()
