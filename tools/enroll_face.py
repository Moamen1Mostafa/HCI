"""
Face enrolment for the team (Lab 6 "people/" folder, but with many photos per person).

    python -m tools.enroll_face --name Moamen --n 40
    python -m training.train_face --purge-photos      # train, then keep only the encodings

Look at the camera and slowly turn your head (left, right, up, down), change distance and,
if you can, the lighting. A photo is saved every 0.3 s when the Haar cascade finds exactly one face.
Press Q to stop early. Photos go to datasets/faces/<name>/ (never committed to git).
"""
import argparse
import os
import time

import cv2

from common.frames import FrameSource
from common.protocol import ROOT
from services.face_features import detect

PROMPTS = ["look straight", "turn a little LEFT", "turn a little RIGHT", "look a little UP", "look a little DOWN",
           "come closer", "move back", "tilt your head", "smile", "neutral face"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--camera", type=int, default=None)
    a = ap.parse_args()
    out = os.path.join(ROOT, "datasets", "faces", a.name)
    os.makedirs(out, exist_ok=True)
    src = FrameSource(camera=a.camera, name="enroll")
    saved, last = len(os.listdir(out)), 0
    target = saved + a.n
    while saved < target:
        ok, frame = src.read()
        if not ok:
            continue
        frame = cv2.flip(frame, 1)
        boxes = detect(frame, scale=0.5)
        view = frame.copy()
        for t, r, b, l in boxes:
            cv2.rectangle(view, (l, t), (r, b), (60, 160, 60), 2)
        if len(boxes) == 1 and time.time() - last > 0.3:
            t, r, b, l = boxes[0]
            pad = int(0.35 * (b - t))
            crop = frame[max(0, t - pad):b + pad, max(0, l - pad):r + pad]
            cv2.imwrite(os.path.join(out, f"{a.name}_{saved:03d}.jpg"), crop)
            saved, last = saved + 1, time.time()
        prompt = PROMPTS[(saved // 4) % len(PROMPTS)]
        cv2.putText(view, f"{a.name}: {saved}/{target}  -  {prompt}", (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
        cv2.imshow("Face enrolment (Q to stop)", view)
        if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
            break
    cv2.destroyAllWindows()
    src.release()
    print(f"{saved} photos in {out}. Now run: python -m training.train_face --purge-photos")


if __name__ == "__main__":
    main()
