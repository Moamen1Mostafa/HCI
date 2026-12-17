"""
Faster use of dollarpy (same $P algorithm, same results).

dollarpy.Recognizer.recognize() resamples + normalises EVERY template on EVERY call.
For long templates (raw dataset strokes, 600-point skeleton clips) that dominates the
time. Normalising a template once gives an equivalent 32-point template (resampling and
normalisation are idempotent), so we do it once up front.
"""
from dollarpy import Point, Recognizer, Template

N = 32


def fast_recognizer(templates, n=N):
    r = Recognizer([])
    r.templates = [Template(t.name, r._normalize(t, n)) for t in templates]
    return r


def points_from_strokes(strokes):
    return [Point(x, y, i + 1) for i, s in enumerate(strokes) for x, y in s]
