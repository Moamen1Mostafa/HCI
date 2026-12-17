"""
Gaze heatmap (Lab 7): Gaussian-kernel density of gaze points, colour-mapped over a screenshot.

    python -m tools.gaze_heatmap labs/data-6.csv --screen 1440x900 --out reports/figures/heatmap_lab_data6.png
    python -m tools.gaze_heatmap experiments/gaze/P01_gesture_T1.csv --bg web/img/menu_screenshot.png
    python -m tools.gaze_heatmap --by-condition       # one heatmap per condition from all experiment CSVs

Input CSV: one "x, y" pixel pair per line (the format of labs/data-6.csv and of our experiments/gaze/*.csv).
"""
import argparse
import glob
import os

import cv2
import numpy as np

from common.protocol import ROOT

BG = os.path.join(ROOT, "web", "img", "menu_screenshot.png")


def load(paths):
    pts = []
    for p in paths:
        if os.path.getsize(p):
            a = np.loadtxt(p, delimiter=",", ndmin=2)
            pts.append(a[:, :2])
    return np.vstack(pts) if pts else np.zeros((0, 2))


def heatmap(points, size, sigma=None, bg=None, alpha=0.6, title=None):
    w, h = size
    sigma = sigma or max(w, h) / 40
    grid = np.zeros((h, w), np.float32)
    p = points[(points[:, 0] >= 0) & (points[:, 0] < w) & (points[:, 1] >= 0) & (points[:, 1] < h)].astype(int)
    np.add.at(grid, (p[:, 1], p[:, 0]), 1)
    grid = cv2.GaussianBlur(grid, (0, 0), sigma)
    if grid.max() > 0:
        grid /= grid.max()
    color = cv2.applyColorMap((grid * 255).astype(np.uint8), cv2.COLORMAP_JET)
    if bg is not None and os.path.exists(bg):
        base = cv2.resize(cv2.imread(bg), (w, h))
    else:
        base = np.full((h, w, 3), 245, np.uint8)
    mask = (grid > 0.04)[..., None]
    a = (alpha * np.clip(grid * 1.6, 0, 1))[..., None]
    out = np.where(mask, (base * (1 - a) + color * a).astype(np.uint8), base)
    if title:
        cv2.rectangle(out, (0, 0), (w, 34), (23, 62, 50), -1)
        cv2.putText(out, title, (12, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", nargs="*")
    ap.add_argument("--screen", default="1920x1080")
    ap.add_argument("--bg", default=BG)
    ap.add_argument("--no-bg", action="store_true")
    ap.add_argument("--sigma", type=float, default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--by-condition", action="store_true")
    a = ap.parse_args()
    size = tuple(int(v) for v in a.screen.lower().split("x"))
    bg = None if a.no_bg else a.bg
    figs = os.path.join(ROOT, "reports", "figures")
    os.makedirs(figs, exist_ok=True)
    if a.by_condition:
        files = glob.glob(os.path.join(ROOT, "experiments", "gaze", "P*_*_*.csv"))
        conds = sorted({os.path.basename(f).split("_")[1] for f in files})
        for c in conds:
            pts = load([f for f in files if os.path.basename(f).split("_")[1] == c])
            out = os.path.join(figs, f"heatmap_condition_{c}.png")
            cv2.imwrite(out, heatmap(pts, size, a.sigma, bg, title=f"Gaze heatmap - {c} - {len(pts)} points"))
            print(out)
        for pid in sorted({os.path.basename(f).split("_")[0] for f in files}):
            pts = load([f for f in files if os.path.basename(f).startswith(pid + "_")])
            out = os.path.join(figs, f"heatmap_{pid}.png")
            cv2.imwrite(out, heatmap(pts, size, a.sigma, bg, title=f"Gaze heatmap - {pid} - {len(pts)} points"))
            print(out)
        return
    pts = load(a.csv)
    out = a.out or os.path.join(figs, "heatmap_" + os.path.splitext(os.path.basename(a.csv[0]))[0] + ".png")
    cv2.imwrite(out, heatmap(pts, size, a.sigma, bg, title=f"Gaze heatmap - {len(pts)} points"))
    print(f"{len(pts)} points -> {out}")


if __name__ == "__main__":
    main()
