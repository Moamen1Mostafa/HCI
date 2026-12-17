"""
Face identification service (rubric item 6): webcam -> Haar cascade -> encoding -> OUR model -> hub.

Run:  python -m services.face_service           (run_all.py --face)

Like the Lab 6 demo it works on a 1/4-size frame for detection and only processes a frame
every `process_every_s`. A name is sent only after it was seen in `stable_frames` frames in a row.

To hub:   {"type":"face_id","faces":1,"label":"Moamen","confidence":0.82}
From hub: {"type":"face_enroll","user_id":"U001","label":"Omar","samples":20}  -> register a face from the tablet
          {"type":"face_forget","label":"Omar"}                                  -> delete it (account deleted)
Enrolment from the tablet stores ONLY the 128-number encodings in models/face_model.pkl, never photos.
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
from services.face_features import FaceModel, detect, encode

MODEL = os.path.join(ROOT, "models", "face_model.pkl")


class FaceService:
    def __init__(self, args):
        self.cfg = load_config()["face"]
        self.args = args
        if os.path.exists(MODEL):
            self.model = FaceModel(pickle.load(open(MODEL, "rb")))
            print(f"[face] model: {len(set(self.model.labels))} people, threshold {self.model.d['threshold']:.2f} ({self.model.d.get('source')})")
        else:
            self.model = FaceModel({"encodings": np.zeros((0, 128)), "labels": [], "threshold": 0.5, "svm": None})
            print("[face] no trained model yet: python -m training.train_face  (or register faces from the tablet)")
        self.lock = threading.Lock()
        self.enroll = None  # {"user_id","label","need","encs"}
        self.hub = HubClient("face", on_message=self.on_hub)
        self.history = []
        self.sent = None

    def on_hub(self, msg):
        if msg.get("type") == "face_enroll":
            with self.lock:
                self.enroll = {"user_id": msg["user_id"], "label": msg["label"], "need": int(msg.get("samples", 20)), "encs": []}
            print(f"[face] enrolling {msg['label']} ...")
        elif msg.get("type") == "face_forget" and msg.get("label"):
            with self.lock:
                self.model.remove(msg["label"])
                self.save()
            print(f"[face] forgot {msg['label']}")

    def save(self):
        pickle.dump(self.model.d, open(MODEL, "wb"))

    def step_enroll(self, enc):
        e = self.enroll
        if enc is None:
            return
        if e["encs"] and min(np.linalg.norm(np.array(e["encs"]) - enc, axis=1)) < 0.08:
            return  # nearly identical to one we have: wait for a different pose
        e["encs"].append(enc)
        n = len(e["encs"])
        self.hub.send({"type": "face_enroll_progress", "n": n, "of": e["need"],
                       "text": "Turn your head slowly left and right…" if n < e["need"] * 0.7 else "Almost done…"})
        if n >= e["need"]:
            with self.lock:
                self.model.remove(e["label"])
                self.model.add(e["label"], e["encs"])
                self.save()
                self.enroll = None
            print(f"[face] {e['label']} registered ({n} encodings)")
            self.hub.send({"type": "face_enroll_result", "ok": True, "user_id": e["user_id"], "label": e["label"],
                           "text": f"Done. Next time we'll greet you by face. We stored {n} encodings, no photos."})

    def run(self):
        src = FrameSource(camera=self.args.camera, name="face")
        last, t_last = None, 0
        while True:
            ok, frame = src.read()
            if not ok:
                continue
            now = time.time()
            if now - t_last < self.cfg["process_every_s"] and not self.enroll:
                self.show(frame, last)
                continue
            t_last = now
            boxes = detect(frame, scale=0.25)  # 1/4 resolution, as in the lab
            label, conf, enc = None, 0.0, None
            if boxes:
                enc = encode(frame, boxes[0])
                if self.enroll:
                    self.step_enroll(enc)
                with self.lock:
                    label, conf = self.model.predict(enc)
            self.history = (self.history + [label])[-self.cfg["stable_frames"]:]
            stable = self.history[-1] if len(set(self.history)) == 1 else None
            msg = {"type": "face_id", "faces": len(boxes), "label": stable, "confidence": round(conf, 3)}
            if (msg["faces"], msg["label"]) != self.sent or now - getattr(self, "t_sent", 0) > 2:
                self.hub.send(msg)
                self.sent, self.t_sent = (msg["faces"], msg["label"]), now
                if stable and stable != "unknown":
                    print(f"[face] {stable} ({conf:.0%})")
            last = (boxes, label, conf)
            self.show(frame, last)

    def show(self, frame, last):
        if self.args.headless:
            return
        view = cv2.flip(frame, 1)
        w = view.shape[1]
        if last:
            boxes, label, conf = last
            for i, (t, r, b, l) in enumerate(boxes):
                l2, r2 = w - r, w - l
                col = (60, 160, 60) if label and label != "unknown" else (60, 110, 200)
                cv2.rectangle(view, (l2, t), (r2, b), col, 2)
                if i == 0:
                    cv2.putText(view, f"{label or '...'} {conf:.0%}", (l2, t - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.7, col, 2)
        if self.enroll:
            cv2.putText(view, f"ENROLLING {self.enroll['label']}: {len(self.enroll['encs'])}/{self.enroll['need']}", (12, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 200, 255), 2)
        cv2.imshow("Face ID service (Haar + our model)", view)
        if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
            raise SystemExit


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", type=int, default=None)
    ap.add_argument("--headless", action="store_true")
    FaceService(ap.parse_args()).run()
