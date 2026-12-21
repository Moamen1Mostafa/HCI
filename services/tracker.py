"""
Skeleton tracking with MediaPipe.

Works with BOTH MediaPipe APIs:
  * new  "Tasks" API  (mediapipe >= 0.10.x, the only one in recent versions)
         needs model files -> downloaded once into ./models/
  * old  "solutions" API (mp.solutions.hands / mp.solutions.pose)

Returns, for every frame:
  hands : list of 21 (x, y, z) landmarks per hand, normalised 0..1
  pose  : list of 33 (x, y, z, visibility) body landmarks, or None
"""
import os
import time
import urllib.request

import mediapipe as mp

from common.protocol import ROOT

MODELS = {
    "hand": ("hand_landmarker.task",
             "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"),
    "pose": ("pose_landmarker_lite.task",
             "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task"),
}

# Hand skeleton (21 joints) – pairs of landmark indices to draw as bones
HAND_CONNECTIONS = [
    (0, 1), (1, 2), (2, 3), (3, 4),          # thumb
    (0, 5), (5, 6), (6, 7), (7, 8),          # index
    (5, 9), (9, 10), (10, 11), (11, 12),     # middle
    (9, 13), (13, 14), (14, 15), (15, 16),   # ring
    (13, 17), (17, 18), (18, 19), (19, 20),  # pinky
    (0, 17),
]
# Upper-body skeleton (pose landmark indices)
POSE_CONNECTIONS = [
    (11, 12), (11, 13), (13, 15), (12, 14), (14, 16),  # arms
    (11, 23), (12, 24), (23, 24),                      # torso
    (0, 11), (0, 12),                                  # head to shoulders
]


def _model_path(kind):
    name, url = MODELS[kind]
    path = os.path.join(ROOT, "models", name)
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        print(f"[tracker] downloading {name} (one time) ...")
        urllib.request.urlretrieve(url, path)
    return path


class SkeletonTracker:
    def __init__(self, max_hands=2, use_pose=True):
        self.use_pose = use_pose
        self.t0 = time.time()
        if hasattr(mp, "solutions"):
            self.api = "solutions"
            self.hands = mp.solutions.hands.Hands(
                max_num_hands=max_hands, model_complexity=0,
                min_detection_confidence=0.6, min_tracking_confidence=0.5)
            self.pose = mp.solutions.pose.Pose(model_complexity=0) if use_pose else None
        else:
            self.api = "tasks"
            from mediapipe.tasks import python as mp_python
            from mediapipe.tasks.python import vision
            self.vision = vision
            self.hands = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=_model_path("hand")),
                running_mode=vision.RunningMode.VIDEO, num_hands=max_hands,
                min_hand_detection_confidence=0.6, min_hand_presence_confidence=0.5,
                min_tracking_confidence=0.5))
            self.pose = vision.PoseLandmarker.create_from_options(vision.PoseLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=_model_path("pose")),
                running_mode=vision.RunningMode.VIDEO, num_poses=1)) if use_pose else None
        print(f"[tracker] MediaPipe {mp.__version__} using '{self.api}' API")

    def process(self, rgb, with_pose=True):
        """rgb: HxWx3 uint8 RGB image. Returns (hands, handedness, pose).
        with_pose=False skips the body model this frame (pose is then None)."""
        if self.api == "solutions":
            res = self.hands.process(rgb)
            hands = [[(l.x, l.y, l.z) for l in h.landmark] for h in (res.multi_hand_landmarks or [])]
            handed = [h.classification[0].label for h in (res.multi_handedness or [])]
            pose = None
            if self.pose and with_pose:
                pr = self.pose.process(rgb)
                if pr.pose_landmarks:
                    pose = [(l.x, l.y, l.z, l.visibility) for l in pr.pose_landmarks.landmark]
            return hands, handed, pose

        ts = int((time.time() - self.t0) * 1000)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        res = self.hands.detect_for_video(image, ts)
        hands = [[(l.x, l.y, l.z) for l in h] for h in res.hand_landmarks]
        handed = [h[0].category_name for h in res.handedness]
        pose = None
        if self.pose and with_pose:
            pr = self.pose.detect_for_video(image, ts)
            if pr.pose_landmarks:
                pose = [(l.x, l.y, l.z, getattr(l, "visibility", 1.0) or 1.0) for l in pr.pose_landmarks[0]]
        return hands, handed, pose

    def close(self):
        for m in (self.hands, self.pose):
            if m is not None and hasattr(m, "close"):
                m.close()
