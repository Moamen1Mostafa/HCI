"""
Record your OWN DollarPy templates with the camera (recommended before the demo:
templates drawn by your team with your hands are more accurate than generated ones).

Run:  python -m tools.record_templates

Keys in the window:
  1 swipe_h   2 swipe_v   3 circle   4 check   5 x   6 triangle
  -> pick which gesture you are recording, then pinch (thumb + index), draw it,
     release. For X, release and pinch again quickly for the second line.
  S  save to templates/recorded_templates.json
  T  test mode: draw anything and see what DollarPy thinks it is
  Q  quit
"""
import json
import math
import os
import time

import cv2

from common.protocol import ROOT, load_config
from services.gesture_recognizer import GestureRecognizer
from services.tracker import HAND_CONNECTIONS, SkeletonTracker

NAMES = {ord("1"): "swipe_h", ord("2"): "swipe_v", ord("3"): "circle",
         ord("4"): "check", ord("5"): "x", ord("6"): "triangle"}
OUT = os.path.join(ROOT, "templates", "recorded_templates.json")


def main():
    g = load_config()["gesture"]
    data = json.load(open(OUT)) if os.path.exists(OUT) else {}
    tracker = SkeletonTracker(max_hands=1, use_pose=False)
    rec = None
    cap = cv2.VideoCapture(g["camera_index"])
    current, test_mode = "circle", False
    pinching, stroke, strokes, finalize_at = False, [], [], None
    msg = ""
    while True:
        ok, frame = cap.read()
        if not ok:
            continue
        frame = cv2.flip(frame, 1)
        h, w = frame.shape[:2]
        hands, _, _ = tracker.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        now = time.time()
        if hands:
            hd = hands[0]
            size = math.dist(hd[0][:2], hd[9][:2]) or 1e-6
            ratio = math.dist(hd[4][:2], hd[8][:2]) / size
            mid = hd[5]  # same anchor as the gesture service
            if not pinching and ratio < g["pinch_close"]:
                pinching, stroke, finalize_at = True, [], None
            elif pinching and ratio > g["pinch_open"]:
                pinching = False
                if len(stroke) > 5:
                    strokes.append(stroke)
                finalize_at = now + 0.6
            if pinching:
                stroke.append((round(mid[0] * 1000, 1), round(mid[1] * 1000, 1)))
            for a, b in HAND_CONNECTIONS:
                cv2.line(frame, (int(hd[a][0] * w), int(hd[a][1] * h)), (int(hd[b][0] * w), int(hd[b][1] * h)), (60, 160, 60), 2)
        if finalize_at and now > finalize_at and not pinching and strokes:
            if test_mode:
                rec = rec or GestureRecognizer(min_score=0)
                name, score = rec.classify(strokes)
                msg = f"DollarPy says: {name} ({score:.2f})"
            else:
                data.setdefault(current, []).append(strokes)
                msg = f"added {current} sample #{len(data[current])} (press S to save)"
            strokes, finalize_at = [], None
        for s in strokes + [stroke]:
            pts = [(int(x / 1000 * w), int(y / 1000 * h)) for x, y in s]
            for p, q in zip(pts, pts[1:]):
                cv2.line(frame, p, q, (70, 110, 200), 4)
        mode = "TEST" if test_mode else f"RECORDING: {current}"
        cv2.putText(frame, mode, (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
        cv2.putText(frame, msg, (12, h - 20), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (70, 110, 200), 2)
        cv2.putText(frame, "1-6 pick | S save | T test | Q quit", (12, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (220, 220, 220), 1)
        cv2.imshow("Record DollarPy templates", frame)
        k = cv2.waitKey(1) & 0xFF
        if k in NAMES:
            current, test_mode = NAMES[k], False
        elif k == ord("t"):
            test_mode, rec = not test_mode, None
        elif k == ord("s"):
            json.dump(data, open(OUT, "w"))
            msg = f"saved {sum(len(v) for v in data.values())} samples to recorded_templates.json"
        elif k in (ord("q"), 27):
            break
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
