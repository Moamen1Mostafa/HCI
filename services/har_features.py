"""
Skeleton -> DollarPy points, exactly like Lab 5's getPoints():

    MediaPipe Holistic pose landmarks for 12 joints
        11/12 shoulders, 13/14 elbows, 15/16 wrists, 17/18 pinky, 19/20 index, 23/24 hips
    every joint's trajectory over the clip is its OWN stroke  ->  Point(x, y, stroke_id)

Used by training/train_har_skeleton.py (videos -> templates) and by
services/action_service.py (live webcam window -> recognise).
"""
import cv2
import numpy as np
from dollarpy import Point

JOINTS = [11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 23, 24]
JOINT_NAMES = ["left_shoulder", "right_shoulder", "left_elbow", "right_elbow", "left_wrist", "right_wrist",
               "left_pinky", "right_pinky", "left_index", "right_index", "left_hip", "right_hip"]


def make_holistic(static=False):
    import mediapipe as mp
    return mp.solutions.holistic.Holistic(static_image_mode=static, model_complexity=0,
                                          min_detection_confidence=0.5, min_tracking_confidence=0.5)


def frame_joints(holistic, bgr):
    """Returns a (12, 3) array of x, y, visibility for one frame, or None."""
    res = holistic.process(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    if not res.pose_landmarks:
        return None, res
    lm = res.pose_landmarks.landmark
    return np.array([[lm[j].x, lm[j].y, lm[j].visibility] for j in JOINTS], dtype=np.float32), res


def to_points(seq, min_vis=0.3):
    """seq: list of (12, 3) arrays (one per frame) -> DollarPy points, one stroke per joint (Lab 5)."""
    pts = []
    for j in range(len(JOINTS)):
        for f in seq:
            if f is not None and f[j, 2] >= min_vis:
                pts.append(Point(float(f[j, 0]) * 640, float(f[j, 1]) * 480, j + 1))
    return pts


def motion_energy(seq):
    """How much the wrists/hands moved in the window (normalised by shoulder width). Low = no action."""
    s = [f for f in seq if f is not None]
    if len(s) < 5:
        return 0.0
    a = np.stack(s)
    shoulder = np.linalg.norm(a[:, 0, :2] - a[:, 1, :2], axis=1).mean() + 1e-6
    hands = a[:, [4, 5, 8, 9], :2]
    return float(np.abs(np.diff(hands, axis=0)).sum(axis=0).max() / shoulder)


def video_sequence(path, holistic, start_s=1.0, length_s=2.0, max_frames=60):
    """Reads `length_s` seconds of a video (starting at start_s) and returns the joint sequence."""
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(start_s * fps))
    seq = []
    n = int(min(max_frames, length_s * fps))
    while len(seq) < n:
        ok, frame = cap.read()
        if not ok:
            break
        if frame.shape[1] < 320:  # KTH is 160x120: upscale helps the pose detector
            frame = cv2.resize(frame, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
        f, _ = frame_joints(holistic, frame)
        seq.append(f)
    cap.release()
    return seq
