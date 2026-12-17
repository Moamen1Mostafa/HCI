"""
Drawn hand gestures ($1 / DollarPy): build templates from the PUBLIC datasets and evaluate them.

    python -m training.train_dollar_gestures

Datasets (University of Washington ACE Lab, see datasets/README.md):
  * $1 Unistroke Recognizer dataset  (Wobbrock et al., 2007)  - 10 users x 16 gestures x 3 speeds x 10 samples
        we use: circle, check, x, triangle
  * $N Mixed Multistroke Gestures, MMG (Anthony & Wobbrock, 2012) - 20 users x 16 gestures
        we use: X (two strokes) -> "x",  line -> "swipe_h" (and rotated 90 degrees -> "swipe_v")

Protocol (same idea as Lab 5: a few samples per class to train, held-out samples to test),
USER-INDEPENDENT so that the test users never appear in the templates:
  train users: $1 s02-s08, MMG first 14 subjects -> 2 samples per class per user and speed "medium"
  test users : $1 s09-s11, MMG last 6 subjects   -> all their "medium" samples
We compare three template sets on the same test set:
  A. Phase II generated templates (templates/default_templates.json)
  B. dataset templates (this script)
  C. A + B merged  (what the live gesture service uses)
Output: templates/dollar_dataset_templates.json, reports/metrics/dollar_gestures.json,
        reports/figures/dollar_gestures_confusion.png
"""
import glob
import json
import math
import os
import random
import re
import time
import xml.etree.ElementTree as ET

from dollarpy import Point, Recognizer, Template

from common.dollar import fast_recognizer
from common.protocol import ROOT
from training.metrics import plot_confusion, report, save_metrics

random.seed(484)
DS = os.path.join(ROOT, "datasets", "dollar")
OUT = os.path.join(ROOT, "templates", "dollar_dataset_templates.json")
UNI_MAP = {"circle": "circle", "check": "check", "x": "x", "triangle": "triangle"}
MMG_MAP = {"X": "x", "line": "swipe_h"}
LABELS = ["circle", "check", "x", "triangle", "swipe_h", "swipe_v"]


def load_unistroke():
    out = []  # (user, speed, label, strokes)
    for f in glob.glob(os.path.join(DS, "xml_logs", "s*", "*", "*.xml")):
        if "pilot" in f:
            continue
        g = ET.parse(f).getroot()
        name = re.sub(r"\d+$", "", g.get("Name"))
        if name not in UNI_MAP:
            continue
        pts = [(float(p.get("X")), float(p.get("Y"))) for p in g.iter("Point")]
        out.append((int(g.get("Subject")), g.get("Speed").lower(), UNI_MAP[name], [pts]))
    return out


def load_mmg():
    out = []
    for f in glob.glob(os.path.join(DS, "*-*-*", "*.xml")):
        g = ET.parse(f).getroot()
        name = g.get("Name").split("~")[0]
        if name not in MMG_MAP:
            continue
        strokes = [[(float(p.get("X")), float(p.get("Y"))) for p in s.iter("Point")] for s in g.iter("Stroke")]
        label = MMG_MAP[name]
        if label == "swipe_h":
            # MMG "line" strokes have various angles: keep mostly-horizontal ones as swipe_h,
            # mostly-vertical ones as swipe_v
            (x0, y0), (x1, y1) = strokes[0][0], strokes[-1][-1]
            ang = abs(math.degrees(math.atan2(y1 - y0, x1 - x0))) % 180
            if 30 < ang < 150:
                label = "swipe_v"
        out.append((int(g.get("Subject")), g.get("Speed").lower(), label, strokes))
    return out


def rotate90(strokes):
    return [[(-y, x) for x, y in s] for s in strokes]


def to_points(strokes):
    return [Point(x, y, i + 1) for i, s in enumerate(strokes) for x, y in s]


def templates_from(samples):
    return [Template(label, to_points(strokes)) for label, strokes in samples]


def evaluate(templates, test, name):
    rec = fast_recognizer(templates)
    y_t, y_p, t0 = [], [], time.time()
    for label, strokes in test:
        res = rec.recognize(to_points(strokes))
        pred = res[0] or "none"
        y_t.append(label)
        y_p.append(pred)
    r = report(y_t, y_p, LABELS)
    r["ms_per_gesture"] = round(1000 * (time.time() - t0) / max(len(test), 1), 1)
    r["templates"] = len(templates)
    print(f"  {name:28s} accuracy {r['accuracy']:.3f}  macro-F1 {r['macro_f1']:.3f}  ({len(templates)} templates, {r['ms_per_gesture']} ms/gesture)")
    return r


def main():
    uni, mmg = load_unistroke(), load_mmg()
    print(f"$1 unistroke samples: {len(uni)}   MMG samples: {len(mmg)}")
    uni_users = sorted({u for u, *_ in uni})
    mmg_users = sorted({u for u, *_ in mmg})
    uni_train_users, uni_test_users = set(uni_users[:7]), set(uni_users[7:])
    mmg_train_users, mmg_test_users = set(mmg_users[:14]), set(mmg_users[14:])
    print(f"$1 train users {sorted(uni_train_users)}  test users {sorted(uni_test_users)}")
    print(f"MMG train users {sorted(mmg_train_users)}  test users {sorted(mmg_test_users)}")

    train, test = [], []
    # training: 2 medium samples per class per training user (Lab 5: "2 samples for each class")
    for u, sp, label, strokes in uni:
        if sp != "medium":
            continue
        (train if u in uni_train_users else test).append((u, label, strokes, "uni"))
    for u, sp, label, strokes in mmg:
        if sp != "medium":
            continue
        (train if u in mmg_train_users else test).append((u, label, strokes, "mmg"))

    picked, seen = [], {}
    for u, label, strokes, src in train:
        k = (src, u, label)
        if seen.get(k, 0) < 2:
            seen[k] = seen.get(k, 0) + 1
            picked.append((label, strokes))
    # swipe_v: MMG lines are mostly horizontal; add rotated copies of horizontal lines (data augmentation)
    hv = [s for l, s in picked if l == "swipe_h"]
    picked += [("swipe_v", rotate90(s)) for s in hv[: max(0, 14 - sum(1 for l, _ in picked if l == "swipe_v"))]]
    test_set = [(label, strokes) for u, label, strokes, src in test]
    test_set += [("swipe_v", rotate90(s)) for l, s in list(test_set) if l == "swipe_h"][:30]
    counts = {l: sum(1 for x, _ in picked if x == l) for l in LABELS}
    tcounts = {l: sum(1 for x, _ in test_set if x == l) for l in LABELS}
    print("templates per class:", counts)
    print("test samples per class:", tcounts)

    # Phase II generated templates
    gen = json.load(open(os.path.join(ROOT, "templates", "default_templates.json")))
    gen_t = [Template(n, to_points(st)) for n, samples in gen.items() for st in samples]
    ds_t = templates_from(picked)

    print("evaluation on held-out USERS:")
    rA = evaluate(gen_t, test_set, "A. Phase II generated")
    rB = evaluate(ds_t, test_set, "B. $1 + MMG dataset")
    rC_all = evaluate(gen_t + ds_t, test_set, "C. merged, all templates")
    # live set: 4 dataset templates per class (different users) keeps recognition fast (~0.4 s)
    live, cnt = [], {}
    for label, strokes in picked:
        if cnt.get(label, 0) < 4:
            cnt[label] = cnt.get(label, 0) + 1
            live.append((label, strokes))
    rC = evaluate(gen_t + templates_from(live), test_set, "D. merged LIVE set")
    plot_confusion(rC["confusion"], LABELS, f"Drawn gestures ($P, merged templates)\nheld-out users · acc {rC['accuracy']:.2f}",
                   "dollar_gestures_confusion.png")
    plot_confusion(rB["confusion"], LABELS, f"$1 + MMG dataset templates · acc {rB['accuracy']:.2f}", "dollar_gestures_confusion_dataset.png")
    plot_confusion(rA["confusion"], LABELS, f"Phase II templates only · acc {rA['accuracy']:.2f}", "dollar_gestures_confusion_phase2.png")

    # save in the same format as default_templates.json: {name: [[stroke [x,y] ...], ...]}
    out = {}
    for label, strokes in live:
        out.setdefault(label, []).append([[[round(x, 1), round(y, 1)] for x, y in s] for s in strokes])
    json.dump(out, open(OUT, "w"), separators=(",", ":"))
    print(f"wrote {OUT}")
    save_metrics("dollar_gestures", {
        "task": "drawn hand gestures (circle, check, x, triangle, swipe_h, swipe_v)",
        "recognizer": "dollarpy ($P point-cloud, as in Lab 5)",
        "datasets": {"$1 unistroke": "http://depts.washington.edu/acelab/proj/dollar/index.html",
                     "$N MMG": "http://depts.washington.edu/acelab/proj/dollar/ndollar.html"},
        "protocol": "user-independent: templates from training users (2 medium-speed samples per class per user), test on unseen users",
        "train_templates_per_class": counts, "test_samples_per_class": tcounts,
        "A_phase2_generated": rA, "B_dataset": rB, "C_merged_all": rC_all, "D_merged_live": rC})


if __name__ == "__main__":
    main()
