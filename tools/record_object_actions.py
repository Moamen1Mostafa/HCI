"""
Record real object trajectories (YOLO-tracked centre) for the $1 object actions.

    python -m tools.record_object_actions --label circle --object cup
    python -m training.train_object_actions

Hold the object in view, press SPACE, perform the movement (circle / shake / lift), stop.
The trajectory of the chosen class is saved to datasets/object_actions/<label>/<n>.json
"""
import argparse
import json
import os
import time

import cv2

from common.frames import FrameSource
from common.protocol import ROOT


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True, choices=["circle", "shake", "lift"])
    ap.add_argument("--object", default="cup")
    ap.add_argument("--seconds", type=float, default=2.5)
    a = ap.parse_args()
    from ultralytics import YOLO
    model = YOLO(os.path.join(ROOT, "models", "yolo_restaurant.pt"))
    out = os.path.join(ROOT, "datasets", "object_actions", a.label)
    os.makedirs(out, exist_ok=True)
    src = FrameSource(name="record_obj")
    rec, t0, pts = False, 0, []
    while True:
        ok, frame = src.read()
        if not ok:
            continue
        frame = cv2.flip(frame, 1)
        r = model.track(frame, persist=True, verbose=False)[0]
        view = r.plot()
        cands = [b for b in r.boxes if model.names[int(b.cls)] == a.object]
        if rec and cands:
            x1, y1, x2, y2 = [float(v) for v in cands[0].xyxy[0]]
            pts.append(((x1 + x2) / 2, (y1 + y2) / 2))
        if rec and time.time() - t0 > a.seconds:
            rec = False
            if len(pts) > 6:
                n = len(os.listdir(out))
                json.dump(pts, open(os.path.join(out, f"{n:03d}.json"), "w"))
                print(f"saved {a.label} #{n} ({len(pts)} points)")
        for p, q in zip(pts, pts[1:]):
            cv2.line(view, (int(p[0]), int(p[1])), (int(q[0]), int(q[1])), (53, 76, 165), 3)
        cv2.putText(view, ("REC " if rec else "SPACE = record ") + f"{a.label} with {a.object}", (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
        cv2.imshow("Record object actions", view)
        k = cv2.waitKey(1) & 0xFF
        if k in (ord("q"), 27):
            break
        if k == ord(" ") and not rec:
            rec, t0, pts = True, time.time(), []


if __name__ == "__main__":
    main()
