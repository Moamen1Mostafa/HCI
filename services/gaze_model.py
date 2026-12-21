"""
Gaze features + models (Lab 7, following sho-87/webcam-eye-tracker: collect eye images while the user
looks at known screen points, then TRAIN a model that maps eyes + head position to screen coordinates).

Features per webcam frame (MediaPipe Face Mesh with iris landmarks, 478 points):
  * two eye crops, rotated so the eyes are level, 36 x 60 grayscale, histogram-equalised
  * 10 geometric numbers: iris position inside each eye (x, y), head position in the image,
    face scale, roll, yaw and pitch proxies
Models (both trained per user on the calibration samples; the better one on held-out points is kept):
  * "ridge":  polynomial ridge regression on the 10 geometric numbers
  * "cnn":    small CNN on the two eye crops + the geometric numbers (like sho-87's eye-image model)
"""
import math

import cv2
import numpy as np

L_EYE = (33, 133)      # outer, inner corner (image left eye)
R_EYE = (362, 263)
L_IRIS, R_IRIS = 468, 473
NOSE = 1
L_LIDS, R_LIDS = (159, 145), (386, 374)
CROP_H, CROP_W = 36, 60


def make_mesh():
    import mediapipe as mp
    return mp.solutions.face_mesh.FaceMesh(max_num_faces=1, refine_landmarks=True,
                                           min_detection_confidence=0.5, min_tracking_confidence=0.5)


def _crop(gray, p_out, p_in, angle):
    c = ((p_out[0] + p_in[0]) / 2, (p_out[1] + p_in[1]) / 2)
    w = math.dist(p_out, p_in) * 1.5
    h = w * CROP_H / CROP_W
    M = cv2.getRotationMatrix2D(c, angle, CROP_W / w)
    M[0, 2] += CROP_W / 2 - c[0]
    M[1, 2] += CROP_H / 2 - c[1]
    eye = cv2.warpAffine(gray, M, (CROP_W, CROP_H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    return cv2.equalizeHist(eye)


def features(mesh, bgr):
    """Returns (eyes 2x36x60 uint8, geo 10 floats) or None when no face."""
    h, w = bgr.shape[:2]
    res = mesh.process(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    if not res.multi_face_landmarks:
        return None
    lm = res.multi_face_landmarks[0].landmark
    P = lambda i: (lm[i].x * w, lm[i].y * h)
    lo, li, ro, ri = P(L_EYE[0]), P(L_EYE[1]), P(R_EYE[1]), P(R_EYE[0])
    angle = math.degrees(math.atan2(ro[1] - lo[1], ro[0] - lo[0]))  # roll
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    eyes = np.stack([_crop(gray, lo, li, angle), _crop(gray, ri, ro, angle)])

    def iris_pos(o, i, iris, lids):
        ax = np.subtract(i, o)
        L = np.linalg.norm(ax) + 1e-6
        u = ax / L
        v = np.array([-u[1], u[0]])
        d = np.subtract(P(iris), o)
        top, bot = P(lids[0]), P(lids[1])
        open_ = math.dist(top, bot) + 1e-6
        return float(d @ u / L), float((d @ v) / open_)

    ix_l, iy_l = iris_pos(lo, li, L_IRIS, L_LIDS)
    ix_r, iy_r = iris_pos(ri, ro, R_IRIS, R_LIDS)
    mid = ((lo[0] + ro[0]) / 2, (lo[1] + ro[1]) / 2)
    iod = math.dist(lo, ro) + 1e-6
    nose = P(NOSE)
    geo = np.array([ix_l, iy_l, ix_r, iy_r, mid[0] / w, mid[1] / h, iod / w, angle / 30,
                    (nose[0] - mid[0]) / iod, (nose[1] - mid[1]) / iod], dtype=np.float32)
    return eyes, geo


# ---------------------------------------------------------------- models
class RidgeGaze:
    name = "ridge"

    # Linear on the 10 iris/head features. Each feature is clamped to the range seen during
    # calibration: the head hardly moves while calibrating, so a later lean or tilt would push a
    # feature far outside that range and the model would extrapolate off the screen.
    # (Tested on the saved calibrations: 102 px vs 196 px for the old degree-2 model, and it stays
    # on screen when the head is tilted ~10 degrees.)
    def fit(self, eyes, geo, y):
        from sklearn.linear_model import Ridge
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler
        geo = np.asarray(geo, dtype=np.float64)
        self.lo, self.hi = geo.min(0), geo.max(0)
        self.m = make_pipeline(StandardScaler(), Ridge(alpha=1.0)).fit(geo, y)
        return self

    def predict(self, eyes, geo):
        geo = np.asarray(geo, dtype=np.float64)
        if getattr(self, "lo", None) is not None:  # models saved before clamping have no range
            geo = np.clip(geo, self.lo, self.hi)
        return self.m.predict(geo)


class CNNGaze:
    name = "cnn"

    def __init__(self, epochs=120):
        self.epochs = epochs

    def _net(self):
        import torch.nn as nn

        class Net(nn.Module):
            def __init__(self):
                super().__init__()
                self.conv = nn.Sequential(
                    nn.Conv2d(2, 16, 3, padding=1), nn.BatchNorm2d(16), nn.ReLU(), nn.MaxPool2d(2),
                    nn.Conv2d(16, 32, 3, padding=1), nn.BatchNorm2d(32), nn.ReLU(), nn.MaxPool2d(2),
                    nn.Conv2d(32, 64, 3, padding=1), nn.BatchNorm2d(64), nn.ReLU(), nn.AdaptiveAvgPool2d((2, 4)), nn.Flatten())
                self.head = nn.Sequential(nn.Linear(64 * 8 + 10, 64), nn.ReLU(), nn.Dropout(0.2), nn.Linear(64, 2))

            def forward(self, e, g):
                import torch
                return self.head(torch.cat([self.conv(e), g], 1))
        return Net()

    def fit(self, eyes, geo, y):
        import torch
        torch.manual_seed(0)
        self.dev = "cuda" if torch.cuda.is_available() else "cpu"
        self.mu, self.sd = geo.mean(0), geo.std(0) + 1e-6
        self.lo, self.hi = geo.min(0), geo.max(0)  # clamp range, see RidgeGaze
        E = torch.tensor(eyes / 255.0, dtype=torch.float32, device=self.dev)
        G = torch.tensor((geo - self.mu) / self.sd, dtype=torch.float32, device=self.dev)
        Y = torch.tensor(y, dtype=torch.float32, device=self.dev)
        self.net = self._net().to(self.dev)
        opt = torch.optim.AdamW(self.net.parameters(), lr=3e-3, weight_decay=1e-3)
        sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, self.epochs)
        n = len(Y)
        for _ in range(self.epochs):
            self.net.train()
            perm = torch.randperm(n, device=self.dev)
            for k in range(0, n, 64):
                idx = perm[k:k + 64]
                e = E[idx] * (0.85 + 0.3 * torch.rand(len(idx), 1, 1, 1, device=self.dev))  # brightness jitter
                loss = torch.nn.functional.smooth_l1_loss(self.net(e, G[idx]), Y[idx], beta=0.05)
                opt.zero_grad()
                loss.backward()
                opt.step()
            sched.step()
        self.net.eval()
        return self

    # The network class is defined inside _net(), so pickle can't save it directly:
    # save its weights instead and rebuild the network when the model is loaded.
    def __getstate__(self):
        state = {k: v for k, v in self.__dict__.items() if k != "net"}
        if "net" in self.__dict__:
            state["net_weights"] = {k: v.cpu() for k, v in self.net.state_dict().items()}
            state["dev"] = "cpu"
        return state

    def __setstate__(self, state):
        weights = state.pop("net_weights", None)
        self.__dict__.update(state)
        if weights is not None:
            import torch
            self.dev = "cuda" if torch.cuda.is_available() else "cpu"
            self.net = self._net().to(self.dev)
            self.net.load_state_dict(weights)
            self.net.eval()

    def predict(self, eyes, geo):
        import torch
        with torch.no_grad():
            E = torch.tensor(np.asarray(eyes) / 255.0, dtype=torch.float32, device=self.dev)
            geo = np.asarray(geo)
            if getattr(self, "lo", None) is not None:
                geo = np.clip(geo, self.lo, self.hi)
            G = torch.tensor((geo - self.mu) / self.sd, dtype=torch.float32, device=self.dev)
            return self.net(E, G).cpu().numpy()


def evaluate(samples, screen_px, cm_per_px, distance_cm, n_holdout=4, seed=0):
    """samples: list of (eyes, geo, (x, y), point_id). Holds out whole calibration POINTS (not frames)."""
    rng = np.random.default_rng(seed)
    pids = sorted({s[3] for s in samples})
    test_pids = set(rng.choice([p for p in pids if p != 0], size=min(n_holdout, max(1, len(pids) - 5)), replace=False).tolist())
    tr = [s for s in samples if s[3] not in test_pids]
    te = [s for s in samples if s[3] in test_pids]
    arr = lambda ss, k: np.array([s[k] for s in ss])
    out = {}
    for M in (RidgeGaze(), CNNGaze()):
        try:
            M.fit(arr(tr, 0), arr(tr, 1), arr(tr, 2))
            p = M.predict(arr(te, 0), arr(te, 1))
            err_px = np.linalg.norm((p - arr(te, 2)) * np.array(screen_px), axis=1)
            mean_px = float(err_px.mean())
            deg = math.degrees(math.atan(mean_px * cm_per_px / distance_cm))
            out[M.name] = {"error_px": round(mean_px, 1), "error_deg": round(deg, 2), "n_train": len(tr), "n_test": len(te)}
        except Exception as e:  # e.g. too few samples
            out[M.name] = {"error_px": float("inf"), "error": str(e)}
    best = min(out, key=lambda k: out[k]["error_px"])
    return best, out
