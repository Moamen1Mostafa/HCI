"""
Movement classification with DollarPy.

WHAT ARE TEMPLATES?
-------------------
DollarPy implements the $P point-cloud recognizer. It does not "learn" like a
neural network; instead you give it a few EXAMPLES of every movement, called
templates. Each template is just a named list of points:

    Template("circle", [Point(x1, y1, 1), Point(x2, y2, 1), ...])

When the user draws a new movement, DollarPy resamples and normalises it, then
compares it with every template and returns the closest one and a score:

    Recognizer(templates).recognize(points)   ->   ("circle", 0.82)

More (and more varied) templates = better accuracy. This project ships with
generated templates (templates/default_templates.json, made by
tools/make_templates.py) and you can add your own recorded examples with
tools/record_templates.py (saved in templates/recorded_templates.json).

The third number in Point(x, y, stroke_id) is the stroke number, so
multi-stroke shapes such as an X (two lines) are supported.

Note: $P ignores drawing direction, so a left swipe and a right swipe look the
same to it. We therefore classify the SHAPE ("swipe_h" = horizontal line) with
DollarPy and then read the direction from the start and end points.
"""
import json
import os

from dollarpy import Point, Recognizer, Template

from common.dollar import fast_recognizer
from common.protocol import ROOT

TEMPLATE_FILES = [
    os.path.join(ROOT, "templates", "default_templates.json"),
    os.path.join(ROOT, "templates", "recorded_templates.json"),
    os.path.join(ROOT, "templates", "dollar_dataset_templates.json"),  # Phase IV: from the $1 + $N MMG datasets
]

# Shape -> what it does in the UI
ACTIONS = {
    "swipe_left": "Next category",
    "swipe_right": "Previous category",
    "swipe_up": "Scroll down the dishes",
    "swipe_down": "Scroll up the dishes",
    "circle": "Open my order (cart)",
    "check": "Confirm / place order",
    "x": "Back / cancel",
    "triangle": "Call staff",
}


def load_templates():
    templates = []
    counts = {}
    for path in TEMPLATE_FILES:
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        for name, samples in data.items():
            for strokes in samples:
                pts = [Point(x, y, sid + 1) for sid, stroke in enumerate(strokes) for x, y in stroke]
                templates.append(Template(name, pts))
                counts[name] = counts.get(name, 0) + 1
    return templates, counts


class GestureRecognizer:
    def __init__(self, min_score=0.15):
        self.templates, self.counts = load_templates()
        if not self.templates:
            raise RuntimeError("No templates found. Run: python -m tools.make_templates")
        self.recognizer = fast_recognizer(self.templates)
        self.min_score = min_score
        print("[dollarpy] templates loaded:", ", ".join(f"{k}×{v}" for k, v in sorted(self.counts.items())))

    def classify(self, strokes):
        """
        strokes: list of strokes, each a list of (x, y) in screen-like
                 coordinates (x to the right, y downward).
        Returns (gesture_name, score) or (None, score).
        """
        pts = [Point(x, y, sid + 1) for sid, s in enumerate(strokes) for x, y in s]
        if len(pts) < 5:
            return None, 0.0
        result = self.recognizer.recognize(pts)
        name, score = result[0], float(result[1] or 0)
        if name is None or score < self.min_score:
            return None, score

        # direction for swipes ($P is direction-invariant)
        if name in ("swipe_h", "swipe_v"):
            first, last = strokes[0][0], strokes[-1][-1]
            dx, dy = last[0] - first[0], last[1] - first[1]
            if name == "swipe_h":
                name = "swipe_right" if dx > 0 else "swipe_left"
            else:
                name = "swipe_down" if dy > 0 else "swipe_up"
        return name, score
