"""
Facial-expression service (rubric item 7): webcam -> Haar face -> OUR CNN (FER-2013) -> smoothed emotion -> hub.

Run:  python -m services.emotion_service         (run_all.py --emotion)

  * Haar cascade finds the face (Lab 6), the crop is converted to 48x48 grayscale
  * our EmotionCNN (models/emotion_cnn.pt, trained by training/train_emotion.py) gives 7 probabilities
  * probabilities are averaged over the last ~2 s (smooth_window_s) so one odd frame does not flip the UI
To hub:  {"type":"emotion","emotion":"happy","conf":0.71,"scores":{...},"face":true}
The context engine turns it into adaptive UI (hub/adaptive.py).
"""
import argparse
import collections
import os
import time

import cv2
import numpy as np
import torch

from common.frames import FrameSource
from common.protocol import ROOT, HubClient, load_config
from services import emotion_model
from services.face_features import detect

MODEL = os.path.join(ROOT, "models", "emotion_cnn.pt")


def preprocess(bgr, box):
    t, r, b, l = box
    h = b - t
    t, b = max(0, t - int(0.05 * h)), b + int(0.05 * h)
    gray = cv2.cvtColor(bgr[t:b, l:r], cv2.COLOR_BGR2GRAY)
    return cv2.resize(gray, (48, 48)).astype(np.float32) / 255.0


class EmotionService:
    def __init__(self, args):
        self.cfg = load_config()["emotion"]
        self.args = args
        self.dev = "cuda" if torch.cuda.is_available() and not args.cpu else "cpu"
        if not os.path.exists(MODEL):
            raise SystemExit("models/emotion_cnn.pt not found. Train it: python -m training.train_emotion")
        self.model, self.classes = emotion_model.load(MODEL, self.dev)
        print(f"[emotion] our CNN loaded ({self.dev}), classes: {self.classes}")
        self.hub = HubClient("emotion")
        self.window = collections.deque()

    @torch.no_grad()
    def classify(self, x):
        t = torch.from_numpy(x)[None, None].to(self.dev)
        p = torch.softmax(self.model(t), 1) + torch.softmax(self.model(t.flip(3)), 1)
        return (p / 2)[0].cpu().numpy()

    def run(self):
        src = FrameSource(camera=self.args.camera, name="emotion")
        t_last, sent_t, state = 0, 0, (None, 0.0, None)
        while True:
            ok, frame = src.read()
            if not ok:
                continue
            now = time.time()
            if now - t_last >= self.cfg["process_every_s"]:
                t_last = now
                boxes = detect(frame, scale=0.5)
                if boxes:
                    self.window.append((now, self.classify(preprocess(frame, boxes[0]))))
                while self.window and now - self.window[0][0] > self.cfg["smooth_window_s"]:
                    self.window.popleft()
                if self.window:
                    avg = np.mean([p for _, p in self.window], axis=0)
                    k = int(avg.argmax())
                    state = (self.classes[k], float(avg[k]), boxes[0] if boxes else None)
                    scores = {c: round(float(v), 3) for c, v in zip(self.classes, avg)}
                else:
                    state, scores = (None, 0.0, None), {}
                if now - sent_t > 0.5:
                    self.hub.send({"type": "emotion", "emotion": state[0], "conf": round(state[1], 3), "scores": scores,
                                   "face": bool(boxes)})
                    sent_t = now
            if not self.args.headless:
                view = cv2.flip(frame, 1)
                emo, conf, box = state
                if box:
                    t, r, b, l = box
                    w = view.shape[1]
                    cv2.rectangle(view, (w - r, t), (w - l, b), (53, 76, 165), 2)
                    cv2.putText(view, f"{emo} {conf:.0%}", (w - r, t - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (53, 76, 165), 2)
                if self.window:
                    avg = np.mean([p for _, p in self.window], axis=0)
                    for i, (c, v) in enumerate(zip(self.classes, avg)):
                        cv2.rectangle(view, (10, 20 + i * 22), (10 + int(160 * v), 36 + i * 22), (50, 62, 23), -1)
                        cv2.putText(view, f"{c} {v:.2f}", (180, 34 + i * 22), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
                cv2.imshow("Emotion service (our FER-2013 CNN)", view)
                if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                    break


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", type=int, default=None)
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--cpu", action="store_true")
    EmotionService(ap.parse_args()).run()
