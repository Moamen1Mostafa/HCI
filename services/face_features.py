"""
Face detection + encoding, as in Lab 6:
  detection : OpenCV Haar cascade (haarcascade_frontalface_default.xml), HOG detector as fallback
  encoding  : face_recognition (dlib ResNet) 128-number face encoding
"""
import os

import cv2
import numpy as np

CASCADE = cv2.CascadeClassifier(os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml"))


def detect(bgr, min_size=60, scale=1.0):
    """Returns face boxes as (top, right, bottom, left) in the ORIGINAL image, biggest first."""
    small = cv2.resize(bgr, None, fx=scale, fy=scale) if scale != 1.0 else bgr
    gray = cv2.equalizeHist(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY))
    faces = CASCADE.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(int(min_size * scale),) * 2)
    boxes = [(int(y / scale), int((x + w) / scale), int((y + h) / scale), int(x / scale)) for x, y, w, h in faces]
    return sorted(boxes, key=lambda b: -(b[2] - b[0]) * (b[1] - b[3]))


def encode(bgr, box=None):
    import face_recognition
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    if box is None:
        boxes = detect(bgr, min_size=40)
        if not boxes:
            boxes = face_recognition.face_locations(rgb, model="hog")
        if not boxes:
            return None
        box = boxes[0]
    enc = face_recognition.face_encodings(rgb, known_face_locations=[box], num_jitters=1)
    return enc[0] if enc else None


class FaceModel:
    """Trained model: SVM over encodings + nearest-neighbour distance for unknown rejection."""

    def __init__(self, d):
        self.d = d
        self.enc = np.asarray(d["encodings"], dtype=np.float32)
        self.labels = list(d["labels"])

    def predict(self, e):
        if e is None or not len(self.enc):
            return "unknown", 0.0
        dist = np.linalg.norm(self.enc - e, axis=1)
        j = int(dist.argmin())
        nn_label, nn_dist = self.labels[j], float(dist[j])
        label = nn_label
        svm = self.d.get("svm")
        if svm is not None and len(set(self.labels)) > 1:
            label = svm.predict([e])[0]
            if label != nn_label:  # SVM and nearest neighbour disagree: use the closer identity's distance
                nn_dist = float(dist[[i for i, l in enumerate(self.labels) if l == label]].min())
        thr = self.d["threshold"]
        conf = max(0.0, min(1.0, 1 - nn_dist / (2 * thr)))
        return (label if nn_dist <= thr else "unknown"), conf

    def add(self, label, encs):
        self.enc = np.vstack([self.enc, np.asarray(encs, np.float32)]) if len(self.enc) else np.asarray(encs, np.float32)
        self.labels += [label] * len(encs)
        self.refit()

    def remove(self, label):
        keep = [i for i, l in enumerate(self.labels) if l != label]
        self.enc, self.labels = self.enc[keep], [self.labels[i] for i in keep]
        self.refit()

    def refit(self):
        from sklearn.svm import SVC
        self.d["encodings"], self.d["labels"] = self.enc, self.labels
        self.d["svm"] = SVC(kernel="linear", C=1.0).fit(self.enc, self.labels) if len(set(self.labels)) > 1 else None
