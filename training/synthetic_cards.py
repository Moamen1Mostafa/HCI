"""
Synthetic training images for our own YOLO class "menu card" (the OLIVE / TABLE table card).

The card image (tools/make_table_card.py) is pasted onto real restaurant photos from our
COCO subset with a random perspective warp, size, rotation, brightness, blur and noise, and
its YOLO box is written next to the photo's existing labels (so the other classes stay labelled).
Real photos of the printed card can be added on top (prepare_yolo_dataset.py --own).
"""
import glob
import os
import random

import cv2
import numpy as np

from common.protocol import ROOT

CARD = os.path.join(ROOT, "web", "ar", "olive_table_card.png")
CLS = 9  # "menu card"


def warp_card(card, bg_w, bg_h):
    h, w = card.shape[:2]
    scale = random.uniform(0.12, 0.42) * bg_w / w
    cw, ch = w * scale, h * scale
    cx, cy = random.uniform(cw * 0.6, bg_w - cw * 0.6), random.uniform(ch * 0.6, bg_h - ch * 0.6)
    ang = np.deg2rad(random.uniform(-35, 35))
    pts = np.array([[-cw / 2, -ch / 2], [cw / 2, -ch / 2], [cw / 2, ch / 2], [-cw / 2, ch / 2]])
    pts[:, 1] *= np.array([random.uniform(0.55, 1.0)] * 2 + [1.0] * 2)       # tilt: top edge further away
    top_shrink = random.uniform(0.7, 1.0)
    pts[:2, 0] *= top_shrink
    R = np.array([[np.cos(ang), -np.sin(ang)], [np.sin(ang), np.cos(ang)]])
    dst = (pts @ R.T + [cx, cy]).astype(np.float32)
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    M = cv2.getPerspectiveTransform(src, dst)
    return M, dst


def make(out_dir, n, val_share=0.2, seed=484):
    random.seed(seed)
    card = cv2.imread(CARD)
    if card is None:
        raise SystemExit("Run python -m tools.make_table_card first")
    for split in ("train", "val"):
        os.makedirs(os.path.join(out_dir, "images", split), exist_ok=True)
        os.makedirs(os.path.join(out_dir, "labels", split), exist_ok=True)
    bgs = sorted(glob.glob(os.path.join(out_dir, "images", "train", "0*.jpg")))
    made = 0
    for i in range(n):
        split = "val" if i < n * val_share else "train"
        bg_path = random.choice(bgs)
        bg = cv2.imread(bg_path)
        H, W = bg.shape[:2]
        M, dst = warp_card(card, W, H)
        warped = cv2.warpPerspective(card, M, (W, H))
        mask = cv2.warpPerspective(np.full(card.shape[:2], 255, np.uint8), M, (W, H))
        # lighting + blur so it looks photographed
        warped = cv2.convertScaleAbs(warped, alpha=random.uniform(0.6, 1.15), beta=random.uniform(-30, 25))
        if random.random() < 0.5:
            k = random.choice([3, 5, 7])
            warped = cv2.GaussianBlur(warped, (k, k), 0)
        m = cv2.GaussianBlur(mask, (3, 3), 0)[..., None] / 255.0
        img = (bg * (1 - m) + warped * m).astype(np.uint8)
        if random.random() < 0.3:  # partial occlusion by a "hand"/object stripe
            x0 = int(random.uniform(dst[:, 0].min(), dst[:, 0].max()))
            cv2.rectangle(img, (x0, int(dst[:, 1].min())), (x0 + random.randint(15, 60), int(dst[:, 1].max())),
                          tuple(int(v) for v in np.random.randint(40, 200, 3)), -1)
        noise = np.random.normal(0, random.uniform(0, 6), img.shape)
        img = np.clip(img + noise, 0, 255).astype(np.uint8)
        x1, y1 = np.clip(dst[:, 0].min(), 0, W), np.clip(dst[:, 1].min(), 0, H)
        x2, y2 = np.clip(dst[:, 0].max(), 0, W), np.clip(dst[:, 1].max(), 0, H)
        name = f"card_{i:04d}"
        cv2.imwrite(os.path.join(out_dir, "images", split, name + ".jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 88])
        labels = open(bg_path.replace("images", "labels").rsplit(".", 1)[0] + ".txt").read().strip().splitlines()
        labels.append(f"{CLS} {(x1 + x2) / 2 / W:.6f} {(y1 + y2) / 2 / H:.6f} {(x2 - x1) / W:.6f} {(y2 - y1) / H:.6f}")
        open(os.path.join(out_dir, "labels", split, name + ".txt"), "w").write("\n".join(labels))
        made += 1
    # some photos used as backgrounds in val come from train: their OTHER objects are seen in training,
    # but the card placement is new. Reported separately in the metrics.
    print(f"synthetic menu-card images: {made}")
