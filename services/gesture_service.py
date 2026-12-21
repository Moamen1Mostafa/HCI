"""
Gesture service: camera -> MediaPipe skeleton -> DollarPy -> hub (TCP socket).

Run:  python -m services.gesture_service

Interaction design (same meaning on every screen):
  * Open palm held ~0.6 s ......... wake up / turn hand control on
  * Move hand ..................... moves the on-screen cursor (index knuckle)
  * Quick pinch (thumb+index) ..... click / select whatever is under the cursor
  * Pinch + draw + release ........ a movement, classified by DollarPy:
        swipe left/right   -> change category
        swipe up/down      -> scroll dishes
        circle             -> open my order
        check mark         -> confirm order
        X                  -> back / cancel
        triangle           -> call staff
    (release and pinch again within 0.45 s to draw a second stroke, e.g. for X)

Events sent to the hub:
  {"type":"presence","person":bool,"hand":bool,"brightness":float,"hand_size":float}
  {"type":"palm"}
  {"type":"cursor","x":0..1,"y":0..1,"pinching":bool,"active":bool}
  {"type":"click","x":..,"y":..}
  {"type":"gesture","name":"circle","score":0.83}
"""
import argparse
import math
import time
from collections import deque

import cv2
import numpy as np

from common.frames import FrameSource
from common.protocol import HubClient, load_config
from services.gesture_recognizer import ACTIONS, GestureRecognizer
from services.tracker import HAND_CONNECTIONS, POSE_CONNECTIONS, SkeletonTracker

GREEN = (60, 160, 60)
TERRA = (70, 110, 200)
WHITE = (255, 255, 255)


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def is_open_palm(h):
    """All four fingers extended: each fingertip is further from the wrist than its middle joint."""
    wrist = h[0]
    extended = sum(dist(h[tip], wrist) > dist(h[pip], wrist) * 1.15 for tip, pip in ((8, 6), (12, 10), (16, 14), (20, 18)))
    thumb_out = dist(h[4], h[17]) > dist(h[3], h[17])
    return extended == 4 and thumb_out


class OneEuro2D:
    """One Euro filter (Casiez, Roussel & Vogel, CHI 2012) for the 2-D cursor.

    The cut-off frequency follows the hand's speed: when the hand is almost still (holding over a
    dish) the cursor is smoothed strongly, so it does not shake; when the hand moves fast it is
    smoothed little, so it does not lag behind. A fixed exponential filter has to pick one of the two.
    """

    def __init__(self, min_cutoff=0.6, beta=8.0, d_cutoff=1.0):
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self.p = self.t = None
        self.v = (0.0, 0.0)

    @staticmethod
    def _alpha(cutoff, dt):
        tau = 1.0 / (2 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, p, t):
        if self.p is None or self.t is None or not 0 < t - self.t < 0.5:  # first point, or hand was lost
            self.p, self.t, self.v = p, t, (0.0, 0.0)
            return p
        dt, self.t = t - self.t, t
        raw_v = ((p[0] - self.p[0]) / dt, (p[1] - self.p[1]) / dt)
        ad = self._alpha(self.d_cutoff, dt)
        self.v = (self.v[0] + ad * (raw_v[0] - self.v[0]), self.v[1] + ad * (raw_v[1] - self.v[1]))
        a = self._alpha(self.min_cutoff + self.beta * math.hypot(*self.v), dt)  # speed in screens per second
        self.p = (self.p[0] + a * (p[0] - self.p[0]), self.p[1] + a * (p[1] - self.p[1]))
        return self.p


class GestureService:
    def __init__(self, args):
        self.cfg = load_config()
        g = self.cfg["gesture"]
        self.g = g
        self.args = args
        self.hub = HubClient("gesture")
        self.tracker = SkeletonTracker(max_hands=2, use_pose=not args.no_pose)
        self.recognizer = GestureRecognizer(min_score=g["min_score"])

        self.active = False          # hand control on (after open palm)
        self.owner_wrist = None      # hand lock: follow the hand that activated
        self.palm_since = None
        self.last_hand_time = 0
        self.cursor = None           # smoothed 0..1
        self.cursor_filter = OneEuro2D(g.get("cursor_min_cutoff", 0.6), g.get("cursor_beta", 8.0))
        self.pinching = False
        self.closed_frames = 0       # frames in a row with thumb and index together
        self.palm_track = deque()    # (time, x, y) of the palm on screen over the last moment
        self.stroke = []             # current stroke (screen coords)
        self.strokes = []            # finished strokes waiting to be classified
        self.finalize_at = None
        self.last_result = ("", 0, 0)  # name, score, time
        self.last_presence_sent = 0

    # ---------------------------------------------------------------- helpers
    def pick_owner_hand(self, hands):
        if not hands:
            return None
        if self.owner_wrist is None:
            return max(hands, key=lambda h: dist(h[0], h[9]))  # biggest (closest) hand
        return min(hands, key=lambda h: dist(h[0], self.owner_wrist))

    def to_screen(self, p):
        # map a central "interaction box" of the camera image to the full screen,
        # so small, comfortable hand movements reach every corner
        x = (p[0] - 0.2) / 0.6
        y = (p[1] - 0.15) / 0.6
        return min(max(x, 0.0), 1.0), min(max(y, 0.0), 1.0)

    # ---------------------------------------------------------------- per frame
    def update(self, hands, pose, brightness, now):
        hand = self.pick_owner_hand(hands)
        hand_size = None

        if hand is None:
            self.closed_frames = 0
            self.palm_track.clear()
            if self.pinching:  # hand vanished mid-pinch: cancel the stroke, and tell the tablet it ended
                self.pinching, self.stroke = False, []
                if self.active and self.cursor:
                    self.hub.send({"type": "cursor", "x": round(self.cursor[0], 4), "y": round(self.cursor[1], 4),
                                   "pinching": False, "active": True})
            if self.active and now - self.last_hand_time > 5:
                self.active, self.owner_wrist = False, None
        else:
            self.last_hand_time = now
            self.owner_wrist = hand[0]
            size = dist(hand[0], hand[9]) or 1e-6
            hand_size = max(p[0] for p in hand) - min(p[0] for p in hand)

            # ---- activation: open palm held ----
            if is_open_palm(hand) and not self.pinching:
                self.palm_since = self.palm_since or now
                if now - self.palm_since > self.g["open_palm_hold_s"]:
                    if not self.active:
                        self.active = True
                        self.hub.send({"type": "palm"})
                        print("[gesture] open palm -> hand control ON")
                    self.palm_since = now + 999  # don't fire again while still open
            else:
                self.palm_since = None

            # ---- cursor: index-finger knuckle (landmark 5), One Euro filtered ----
            # The knuckle barely moves when the thumb closes, so a pinch does
            # not shift the cursor away from the button being selected.
            self.cursor = self.cursor_filter(self.to_screen(hand[5]), now)

            # ---- pinch with hysteresis ----
            # A pinch can only START while the hand is nearly still and the fingers stay together for
            # two frames in a row. A waving or fast-moving hand can look pinched for a frame (side view,
            # motion blur), which drew a trail and locked the selection. Once started, the pinch may
            # move (to draw a shape) and ends with the usual hysteresis.
            ratio = dist(hand[4], hand[8]) / size
            self.closed_frames = self.closed_frames + 1 if ratio < self.g["pinch_close"] else 0
            px, py = self.to_screen(hand[9])  # palm centre: does not move when the fingers pinch
            self.palm_track.append((now, px, py))
            while now - self.palm_track[0][0] > self.g.get("pinch_still_s", 0.3):
                self.palm_track.popleft()
            xs, ys = [q[1] for q in self.palm_track], [q[2] for q in self.palm_track]
            still = max(max(xs) - min(xs), max(ys) - min(ys)) < self.g.get("pinch_max_move", 0.05)  # share of the screen
            if not self.pinching and self.closed_frames >= 2 and still:
                self.pinching = True
                self.stroke = []
                self.finalize_at = None  # continuing a multi-stroke gesture
            elif self.pinching and ratio > self.g["pinch_open"]:
                self.pinching = False
                self.on_release(now)

            if self.pinching:
                self.stroke.append((self.cursor[0] * 1000, self.cursor[1] * 1000))

            if self.active:
                self.hub.send({"type": "cursor", "x": round(self.cursor[0], 4), "y": round(self.cursor[1], 4),
                               "pinching": self.pinching, "active": True})

        # ---- classify after a short pause (allows multi-stroke shapes) ----
        if self.finalize_at and now >= self.finalize_at and not self.pinching:
            self.finalize()

        # ---- presence / context (about 3 times a second) ----
        if now - self.last_presence_sent > 0.3:
            person = False
            if pose:
                person = pose[11][3] > 0.5 and pose[12][3] > 0.5  # both shoulders visible
            self.hub.send({"type": "presence", "person": bool(person or hands), "hand": hand is not None,
                           "brightness": round(brightness, 1), "hand_size": round(hand_size, 3) if hand_size else None})
            self.last_presence_sent = now
        return hand

    def on_release(self, now):
        if not self.stroke:
            return
        xs = [p[0] for p in self.stroke]
        ys = [p[1] for p in self.stroke]
        travel = max(max(xs) - min(xs), max(ys) - min(ys)) / 1000
        if travel < self.g["click_max_travel"] and not self.strokes:
            if self.active:
                self.hub.send({"type": "click", "x": self.cursor[0], "y": self.cursor[1]})
            self.stroke = []
            return
        if len(self.stroke) >= 3:
            self.strokes.append(self.stroke)
        self.stroke = []
        self.finalize_at = now + 0.45

    def finalize(self):
        strokes, self.strokes, self.finalize_at = self.strokes, [], None
        if not self.active or sum(len(s) for s in strokes) < self.g["min_stroke_points"]:
            return
        name, score = self.recognizer.classify(strokes)
        self.last_result = (name or "not recognised", score, time.time())
        if name:
            print(f"[gesture] {name:12s} score={score:.2f} -> {ACTIONS.get(name, '')}")
            self.hub.send({"type": "gesture", "name": name, "score": round(score, 3)})
        else:
            print(f"[gesture] not recognised (best score {score:.2f})")
            self.hub.send({"type": "gesture", "name": "unknown", "score": round(score, 3)})

    # ---------------------------------------------------------------- drawing
    def draw(self, frame, hands, pose, owner, brightness):
        h, w = frame.shape[:2]
        if pose:
            for a, b in POSE_CONNECTIONS:
                if pose[a][3] > 0.5 and pose[b][3] > 0.5:
                    cv2.line(frame, (int(pose[a][0] * w), int(pose[a][1] * h)),
                             (int(pose[b][0] * w), int(pose[b][1] * h)), (200, 200, 200), 2)
        for hand in hands:
            color = GREEN if hand is owner else (150, 150, 150)
            for a, b in HAND_CONNECTIONS:
                cv2.line(frame, (int(hand[a][0] * w), int(hand[a][1] * h)),
                         (int(hand[b][0] * w), int(hand[b][1] * h)), color, 2)
            for p in hand:
                cv2.circle(frame, (int(p[0] * w), int(p[1] * h)), 3, WHITE, -1)
        # interaction box
        cv2.rectangle(frame, (int(0.2 * w), int(0.15 * h)), (int(0.8 * w), int(0.75 * h)), (90, 90, 90), 1)
        # current strokes
        for s in self.strokes + [self.stroke]:
            pts = [(int((x / 1000 * 0.6 + 0.2) * w), int((y / 1000 * 0.6 + 0.15) * h)) for x, y in s]
            for p, q in zip(pts, pts[1:]):
                cv2.line(frame, p, q, TERRA, 4)
        status = "HAND CONTROL ON" if self.active else "Show open palm to start"
        cv2.putText(frame, status, (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.7, GREEN if self.active else WHITE, 2)
        cv2.putText(frame, f"pinch: {'YES' if self.pinching else 'no'}   light: {brightness:.0f}", (12, 56),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, WHITE, 1)
        name, score, t = self.last_result
        if name and time.time() - t < 2.5:
            cv2.putText(frame, f"DollarPy: {name} ({score:.2f})", (12, h - 18), cv2.FONT_HERSHEY_SIMPLEX, 0.8, TERRA, 2)
        hub_ok = self.hub.connected.is_set()
        cv2.putText(frame, "hub: connected" if hub_ok else "hub: waiting...", (w - 190, 28),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, GREEN if hub_ok else (0, 0, 255), 1)

    # ---------------------------------------------------------------- main loop
    def run(self):
        # Phase IV: frames come from the shared camera server when it runs
        # (several services need the webcam), otherwise straight from the camera.
        cap = FrameSource(camera=self.args.camera, name="gesture")
        if not cap.opened():
            raise SystemExit("Camera not found. Try --camera 1")
        print("[gesture] running. Press Q in the preview window to quit.")
        try:
            while True:
                ok, frame = cap.read()
                if not ok:
                    time.sleep(0.05)
                    continue
                if self.g["mirror"]:
                    frame = cv2.flip(frame, 1)
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                brightness = float(np.mean(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)))
                # The body model is only needed for "is someone seated" (sent 3x a second), so it runs on
                # every 5th frame; the hands run on every frame, which keeps the cursor fast.
                self.frame_n = getattr(self, "frame_n", 0) + 1
                hands, _, p = self.tracker.process(rgb, with_pose=self.frame_n % 5 == 1)
                if self.frame_n % 5 == 1:
                    self.last_pose = p
                pose = getattr(self, "last_pose", None)
                owner = self.update(hands, pose, brightness, time.time())
                if self.g["show_preview_window"] and not self.args.headless:
                    self.draw(frame, hands, pose, owner, brightness)
                    cv2.imshow("Gesture service - skeleton + DollarPy", frame)
                    if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                        break
        finally:
            cap.release()
            cv2.destroyAllWindows()
            self.tracker.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", type=int, default=None)
    ap.add_argument("--headless", action="store_true", help="no preview window")
    ap.add_argument("--no-pose", action="store_true", help="hands only (faster on slow laptops)")
    GestureService(ap.parse_args()).run()
