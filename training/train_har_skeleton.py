"""
Skeleton action recognition with $1 (DollarPy), trained on VIDEOS per class (Lab 5 method).

    python -m training.train_har_skeleton                 # KTH + our own clips
    python -m training.train_har_skeleton --own-only      # only datasets/har/<class>/*.mp4

Datasets
  * KTH Human Actions (Schuldt, Laptev & Caputo, ICPR 2004) - 25 people x 4 scenarios per class.
    Classes used and what they do in the restaurant:
        handwaving   -> "wave"    : call a waiter
        handclapping -> "clap"    : open the games
        boxing       -> "boxing"  : push away = back / dismiss
  * our own clips recorded with tools/record_har.py into datasets/har/<class>/<person>_<n>.mp4
    (e.g. wave, raise_hand, thumbs_up). They are merged with the KTH classes.

Protocol (Lab 5: "2 samples for each class to train, 1 to test"), person-independent:
  training people: 2 clips per class each -> templates
  test people    : never seen in the templates, every clip is a test sample
For every clip a 2-second window is turned into points: 12 joints, each its own stroke id.
Output: models/har_templates.json, reports/metrics/har_skeleton.json, reports/figures/har_skeleton_confusion.png
"""
import argparse
import glob
import json
import os
import re
import time
import zipfile

import numpy as np
from dollarpy import Point, Recognizer, Template

from common.dollar import fast_recognizer
from common.protocol import ROOT
from services.har_features import make_holistic, motion_energy, to_points, video_sequence
from training.metrics import plot_confusion, report, save_metrics

KTH_MAP = {"handwaving": "wave", "handclapping": "clap", "boxing": "boxing"}
KTH_DIR = os.path.join(ROOT, "datasets", "kth")
OWN_DIR = os.path.join(ROOT, "datasets", "har")
OUT = os.path.join(ROOT, "models", "har_templates.json")
CACHE = os.path.join(ROOT, "datasets", "har_cache.npz")


def extract_kth():
    for cls in KTH_MAP:
        z = os.path.join(ROOT, "datasets", "raw", f"kth_{cls}.zip")
        d = os.path.join(KTH_DIR, cls)
        if os.path.exists(z) and not glob.glob(os.path.join(d, "*.avi")):
            print(f"unzipping {z}")
            zipfile.ZipFile(z).extractall(d)


def list_clips(own_only):
    clips = []  # (label, person, clip_id, path)
    if not own_only:
        for cls, label in KTH_MAP.items():
            for p in sorted(glob.glob(os.path.join(KTH_DIR, cls, "*.avi"))):
                m = re.match(r"person(\d+)_\w+_d(\d)_uncomp", os.path.basename(p))
                if m:
                    clips.append((label, f"kth{int(m.group(1)):02d}", int(m.group(2)), p))
    for p in sorted(glob.glob(os.path.join(OWN_DIR, "*", "*.mp4")) + glob.glob(os.path.join(OWN_DIR, "*", "*.avi"))):
        label = os.path.basename(os.path.dirname(p))
        stem = os.path.splitext(os.path.basename(p))[0]
        person, _, n = stem.rpartition("_")
        clips.append((label, "own-" + (person or "me"), int(n) if n.isdigit() else 0, p))
    return clips


def sequences(clips):
    cache = dict(np.load(CACHE, allow_pickle=True)) if os.path.exists(CACHE) else {}
    hol = make_holistic()
    out, t0 = {}, time.time()
    for i, (label, person, cid, path) in enumerate(clips):
        key = os.path.relpath(path, ROOT)
        if key not in cache:
            seq = video_sequence(path, hol, start_s=1.0, length_s=2.0)
            arr = np.stack([f if f is not None else np.full((12, 3), np.nan, np.float32) for f in seq]) if seq else np.zeros((0, 12, 3))
            cache[key] = arr
            if (i + 1) % 20 == 0:
                print(f"  {i + 1}/{len(clips)} clips ({time.time() - t0:.0f}s)")
                np.savez_compressed(CACHE, **cache)
        arr = cache[key]
        out[key] = [None if np.isnan(f).any() else f for f in arr]
    np.savez_compressed(CACHE, **cache)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--own-only", action="store_true")
    ap.add_argument("--train-people", type=int, default=16, help="KTH people 1..N train, the rest test")
    a = ap.parse_args()
    extract_kth()
    clips = list_clips(a.own_only)
    if not clips:
        raise SystemExit("No clips found. Download KTH (datasets/README.md) or record with: python -m tools.record_har")
    print(f"{len(clips)} clips, classes: {sorted({c[0] for c in clips})}")
    seqs = sequences(clips)

    people = sorted({c[1] for c in clips})
    kth_people = [p for p in people if p.startswith("kth")]
    own_people = [p for p in people if p.startswith("own")]
    train_people = set(kth_people[:a.train_people])
    # own recordings: if several people recorded, hold one person out; else hold out each person's last clip
    if len(own_people) > 1:
        train_people |= set(own_people[:-1])
    train, test = [], []
    per_count = {}
    for label, person, cid, path in clips:
        pts = to_points(seqs[os.path.relpath(path, ROOT)])
        if len(pts) < 50:
            continue
        own_single = person.startswith("own") and len(own_people) == 1
        if person in train_people or (own_single and cid < 3):
            k = (label, person)
            if per_count.get(k, 0) < 2:  # Lab 5: 2 samples per class (per person) to train
                per_count[k] = per_count.get(k, 0) + 1
                train.append((label, pts, path))
        else:
            test.append((label, pts, path))
    labels = sorted({l for l, *_ in train})
    print(f"templates: {len(train)}  test clips: {len(test)}  classes: {labels}")
    rec = fast_recognizer([Template(l, p) for l, p, _ in train])
    y_t, y_p, t0 = [], [], time.time()
    for l, pts, _ in test:
        y_t.append(l)
        y_p.append(rec.recognize(pts)[0] or "none")
    ms = 1000 * (time.time() - t0) / max(len(test), 1)
    r = report(y_t, y_p, labels)
    print(f"accuracy on unseen people: {r['accuracy']:.3f}  macro-F1 {r['macro_f1']:.3f}  ({ms:.0f} ms per clip)")
    plot_confusion(r["confusion"], labels, f"Skeleton actions ($1, 12 joints as strokes)\nunseen people · acc {r['accuracy']:.2f}",
                   "har_skeleton_confusion.png")
    # motion energy of real actions (used as a "no action" threshold in the live service)
    energies = [motion_energy(seqs[os.path.relpath(p, ROOT)]) for _, _, p in train]
    thr = float(np.percentile(energies, 10)) * 0.6 if energies else 1.0
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump({"labels": labels, "motion_threshold": thr, "joints": "11,12,13,14,15,16,17,18,19,20,23,24",
               "templates": [{"label": l, "points": [[round(p.x, 1), round(p.y, 1), p.strokeId] for p in pts]} for l, pts, _ in train]},
              open(OUT, "w"), separators=(",", ":"))
    print(f"wrote {OUT} (motion threshold {thr:.2f})")
    save_metrics("har_skeleton", {"method": "MediaPipe Holistic pose -> 12 joints as separate strokes -> dollarpy (Lab 5)",
                                  "datasets": {"KTH": "https://www.csc.kth.se/cvap/actions/", "own": OWN_DIR},
                                  "protocol": f"person-independent: KTH people 1-{a.train_people} give 2 clips per class as templates; "
                                              f"other people are the test set; 2-second window per clip",
                                  "n_templates": len(train), "n_test": len(test), "ms_per_clip": round(ms), **r,
                                  "motion_threshold": thr})


if __name__ == "__main__":
    main()
