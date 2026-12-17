"""
$1 templates for OBJECT actions: the trajectory of a YOLO-tracked object's centre (rubric item 5).

    python -m tools.record_object_actions --label circle     # optional: record real trajectories
    python -m training.train_object_actions

Actions
  circle : move the cup in a circle         -> "refill?" (drinks)
  shake  : shake the cup / phone sideways    -> call staff
  lift   : lift the menu card up             -> show the featured dish in AR
Sources (all turned into Point(x, y, 1) lists like the skeleton/hand gestures):
  * circle: the "circle" class of the $1 Unistroke dataset (a circle is a circle, drawn or moved)
  * shake / lift: parametric trajectories with random size, speed, tilt and jitter (clearly marked
    "generated" in the metrics)
  * real recordings from tools/record_object_actions.py (datasets/object_actions/<label>/*.json)
Protocol: templates from $1 training users + generated seed A + half of the recordings;
test on $1 test users + generated seed B + the other half of the recordings.
Output: models/object_action_templates.json, reports/metrics/object_actions.json, reports/figures/object_actions_confusion.png
"""
import glob
import json
import math
import os
import random

from dollarpy import Point, Template

from common.dollar import fast_recognizer
from common.protocol import ROOT
from training.metrics import plot_confusion, report, save_metrics
from training.train_dollar_gestures import load_unistroke

OUT = os.path.join(ROOT, "models", "object_action_templates.json")
REC = os.path.join(ROOT, "datasets", "object_actions")
LABELS = ["circle", "shake", "lift"]


def gen_shake(rng):
    n, cycles, amp = rng.randint(30, 60), rng.uniform(2, 4.5), rng.uniform(40, 120)
    tilt, drift = rng.uniform(-0.25, 0.25), rng.uniform(-20, 20)
    pts = []
    for i in range(n):
        t = i / (n - 1)
        x = amp * math.sin(2 * math.pi * cycles * t)
        y = tilt * x + drift * t + rng.gauss(0, amp * 0.06)
        pts.append((x + rng.gauss(0, amp * 0.04), y))
    return pts


def gen_lift(rng):
    n, h = rng.randint(15, 40), rng.uniform(80, 220)
    sway = rng.uniform(-0.25, 0.25)
    return [(sway * h * (i / (n - 1)) + rng.gauss(0, h * 0.03), -h * (i / (n - 1)) ** rng.uniform(0.7, 1.3)) for i in range(n)]


def load_recorded():
    out = []
    for f in glob.glob(os.path.join(REC, "*", "*.json")):
        out.append((os.path.basename(os.path.dirname(f)), [tuple(p) for p in json.load(open(f))]))
    return out


def main():
    uni = [(u, l, s[0]) for u, sp, l, s in load_unistroke() if l == "circle" and sp == "medium"]
    users = sorted({u for u, *_ in uni})
    tr_users = set(users[:7])
    ra, rb = random.Random(1), random.Random(2)
    train, test = [], []
    cnt = {}
    for u, l, s in uni:
        if u in tr_users:
            if cnt.get(u, 0) < 2:
                cnt[u] = cnt.get(u, 0) + 1
                train.append(("circle", s))
        else:
            test.append(("circle", s))
    train += [("shake", gen_shake(ra)) for _ in range(10)] + [("lift", gen_lift(ra)) for _ in range(10)]
    test += [("shake", gen_shake(rb)) for _ in range(30)] + [("lift", gen_lift(rb)) for _ in range(30)]
    rec = load_recorded()
    random.Random(3).shuffle(rec)
    train += rec[::2]
    test += rec[1::2]
    tpl = [Template(l, [Point(x, y, 1) for x, y in s]) for l, s in train]
    r_ = fast_recognizer(tpl)
    y_t, y_p = [], []
    for l, s in test:
        y_t.append(l)
        y_p.append(r_.recognize([Point(x, y, 1) for x, y in s])[0] or "none")
    r = report(y_t, y_p, LABELS)
    print(f"object actions: {len(tpl)} templates, {len(test)} test trajectories, accuracy {r['accuracy']:.3f}")
    plot_confusion(r["confusion"], LABELS, f"Object trajectory actions ($1) · acc {r['accuracy']:.2f}", "object_actions_confusion.png")
    json.dump({"templates": [{"label": l, "points": [[round(x, 1), round(y, 1)] for x, y in s]} for l, s in train]},
              open(OUT, "w"), separators=(",", ":"))
    save_metrics("object_actions", {"method": "YOLO-tracked object centre trajectory -> dollarpy",
                                    "sources": {"circle": "$1 unistroke dataset (held-out users for test)",
                                                "shake/lift": "generated parametric trajectories (different random seeds for train/test)",
                                                "recorded": len(rec)},
                                    "n_templates": len(tpl), "n_test": len(test), **r})


if __name__ == "__main__":
    main()
