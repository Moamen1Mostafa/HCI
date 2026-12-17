"""
Record your own skeleton-action clips (Lab 5: "videos per class" dataset).

    python -m tools.record_har --label wave --person moamen --n 3
    python -m training.train_har_skeleton            # rebuild templates with KTH + your clips

Press SPACE to record one 3-second clip (a countdown shows first), Q to quit.
Clips go to datasets/har/<label>/<person>_<n>.mp4. Record at least 3 per person per class
(2 become templates, 1 is the test clip, as in the lab).
"""
import argparse
import os
import time

import cv2

from common.frames import FrameSource
from common.protocol import ROOT


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--person", default="me")
    ap.add_argument("--n", type=int, default=3)
    ap.add_argument("--seconds", type=float, default=3.0)
    a = ap.parse_args()
    out = os.path.join(ROOT, "datasets", "har", a.label)
    os.makedirs(out, exist_ok=True)
    src = FrameSource(name="record_har")
    k = len([f for f in os.listdir(out) if f.startswith(a.person + "_")])
    done = 0
    while done < a.n:
        ok, frame = src.read()
        if not ok:
            continue
        view = cv2.flip(frame, 1)
        cv2.putText(view, f"{a.label}: clip {done + 1}/{a.n} - SPACE to record, Q to quit", (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        cv2.imshow("Record HAR clips", view)
        key = cv2.waitKey(1) & 0xFF
        if key in (ord("q"), 27):
            break
        if key == ord(" "):
            t0 = time.time()
            while time.time() - t0 < 2:  # countdown
                ok, f = src.read()
                v = cv2.flip(f, 1)
                cv2.putText(v, str(2 - int(time.time() - t0)), (v.shape[1] // 2, v.shape[0] // 2), cv2.FONT_HERSHEY_SIMPLEX, 4, (53, 76, 165), 8)
                cv2.imshow("Record HAR clips", v)
                cv2.waitKey(1)
            path = os.path.join(out, f"{a.person}_{k}.mp4")
            h, w = frame.shape[:2]
            vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 25, (w, h))
            t0, n = time.time(), 0
            # 1 s lead-in is skipped by the trainer (start_s=1.0), so record seconds + 1
            while time.time() - t0 < a.seconds + 1:
                ok, f = src.read()
                if ok:
                    vw.write(f)
                    n += 1
                    v = cv2.flip(f, 1)
                    cv2.putText(v, "REC", (12, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 255), 3)
                    cv2.imshow("Record HAR clips", v)
                    cv2.waitKey(1)
            vw.release()
            print(f"saved {path} ({n} frames)")
            k, done = k + 1, done + 1
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
