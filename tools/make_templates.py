"""
Generates the default DollarPy templates (templates/default_templates.json).

Run:  python -m tools.make_templates

Each gesture gets several slightly different examples (size, aspect ratio,
start point, wobble) so the recognizer tolerates how different people draw.
Recorded templates from tools/record_templates.py are stored separately and
are loaded on top of these.
"""
import json
import math
import os
import random

from common.protocol import ROOT

random.seed(484)


def line(p, q, n=24):
    return [(p[0] + (q[0] - p[0]) * t / (n - 1), p[1] + (q[1] - p[1]) * t / (n - 1)) for t in range(n)]


def poly(points, n_per_seg=16):
    out = []
    for a, b in zip(points, points[1:]):
        seg = line(a, b, n_per_seg)
        out.extend(seg if not out else seg[1:])
    return out


def jitter(stroke, amount):
    return [(round(x + random.uniform(-amount, amount), 2), round(y + random.uniform(-amount, amount), 2)) for x, y in stroke]


def circle(start_angle, aspect=1.0, n=48, sweep=2 * math.pi * 1.05, clockwise=True):
    d = 1 if clockwise else -1
    return [(100 + 80 * math.cos(start_angle + d * sweep * i / (n - 1)),
             100 + 80 * aspect * math.sin(start_angle + d * sweep * i / (n - 1))) for i in range(n)]


def build():
    t = {}
    # horizontal line (direction decided later from start/end points)
    t["swipe_h"] = [[jitter(line((0, 100 + s), (200, 100 - s)), 2)] for s in (0, 8, -8, 15, -15, 4)]
    # vertical line
    t["swipe_v"] = [[jitter(line((100 + s, 0), (100 - s, 200)), 2)] for s in (0, 8, -8, 15, -15, 4)]
    # circle: different start points, both directions, slightly oval
    t["circle"] = [[jitter(circle(a, asp, clockwise=cw), 2)]
                   for a, asp, cw in [(0, 1, True), (math.pi / 2, 0.9, False), (math.pi, 1.1, True),
                                      (-math.pi / 2, 1.0, False), (math.pi / 4, 0.85, True), (3, 1.15, False)]]
    # check mark: short stroke down-right, long stroke up-right
    t["check"] = [[jitter(poly([(0, 100 + a), (60 + b, 160), (200, 0 + c)]), 2)]
                  for a, b, c in [(0, 0, 0), (20, -10, 20), (-15, 10, -10), (10, 20, 30), (30, 0, 10)]]
    # X: two strokes ...
    x2 = [[jitter(line((0, 0), (200, 200)), 2), jitter(line((200, 0 + s), (0, 200 - s)), 2)] for s in (0, 10, -10, 20)]
    # ... or drawn without releasing (one continuous stroke)
    x1 = [[jitter(poly([(0, 0), (200, 200), (200 + s, 0), (0, 200)]), 2)] for s in (0, -15, 10)]
    t["x"] = x2 + x1
    # triangle
    t["triangle"] = [[jitter(poly([(100 + a, 0), (200, 180 + b), (0, 180 - b), (100 + a, 0)]), 2)]
                     for a, b in [(0, 0), (15, 10), (-15, -10), (5, 20), (-5, -15)]]
    return t


if __name__ == "__main__":
    out = os.path.join(ROOT, "templates", "default_templates.json")
    data = build()
    with open(out, "w") as f:
        json.dump(data, f)
    print("Wrote", out, {k: len(v) for k, v in data.items()})
