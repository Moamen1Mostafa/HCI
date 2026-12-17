"""
Survey analysis for the Phase II report.

1. In Google Forms open Responses → the green Sheets icon → File → Download → CSV.
2. Run:   python -m tools.analyze_survey responses.csv
3. It prints a results table (paste it into the report's "Results" table) and saves
   one bar chart per question in survey_results/ (insert them in the report).

The questions are matched to the CSV columns by keywords, so the exact column
titles do not matter. Multi-select answers (Q2, Q6) are split on ", ".
"""
import csv
import os
import sys
from collections import Counter, OrderedDict

QUESTIONS = OrderedDict([
    ("Q1", (["how often", "eat at restaurants"], False, "Restaurant visits")),
    ("Q2", (["which methods", "order food"], True, "Ordering methods used")),
    ("Q3", (["find the dish"], False, "Ease of finding a dish")),
    ("Q4", (["hand gestures to navigate"], False, "Comfort with hand gestures")),
    ("Q5", (["camera-tracked", "tracked physical object"], False, "Comfort with a tracked object")),
    ("Q6", (["concerns"], True, "Concerns")),
    ("Q7", (["how likely"], False, "Likelihood to try")),
    ("Q8", (["failed to recognize", "failed to recognise", "prefer to do"], False, "Preferred recovery")),
])

POSITIVE = {"Q3": ["Very easy", "Easy"], "Q4": ["Very comfortable", "Somewhat comfortable"],
            "Q5": ["Very comfortable", "Somewhat comfortable"], "Q7": ["Very likely", "Somewhat likely"]}


def find_column(headers, keywords):
    for h in headers:
        if any(k in h.lower() for k in keywords):
            return h
    return None


def main(path):
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        sys.exit("The CSV has no responses.")
    n = len(rows)
    headers = list(rows[0].keys())
    print(f"Responses: {n}\n")
    out_dir = os.path.join(os.path.dirname(os.path.abspath(path)), "survey_results")
    os.makedirs(out_dir, exist_ok=True)
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        plt = None
        print("(matplotlib not installed: tables only. pip install matplotlib for charts)\n")

    summary = []
    for q, (keys, multi, title) in QUESTIONS.items():
        col = find_column(headers, keys)
        if not col:
            print(f"{q}: column not found (looked for {keys})\n")
            continue
        c = Counter()
        answered = 0
        for r in rows:
            v = (r.get(col) or "").strip()
            if not v:
                continue
            answered += 1
            for part in (v.split(", ") if multi else [v]):
                c[part.strip()] += 1
        print(f"{q} · {title}  ({answered} answered{', multiple answers allowed' if multi else ''})")
        for ans, k in c.most_common():
            print(f"   {k / answered * 100:5.1f}%  ({k:3d})  {ans}")
        top, top_k = c.most_common(1)[0]
        line = f"{top} ({top_k / answered * 100:.0f}%)"
        if q in POSITIVE:
            pos = sum(c[a] for a in POSITIVE[q])
            line = f"{pos / answered * 100:.0f}% positive ({' / '.join(POSITIVE[q])}); most common: {top}"
        summary.append((q, line))
        print()
        if plt:
            labels = [a for a, _ in c.most_common()]
            vals = [c[a] / answered * 100 for a in labels]
            fig, ax = plt.subplots(figsize=(7, 0.45 * len(labels) + 1.2))
            ax.barh(labels[::-1], vals[::-1], color="#173e32")
            ax.set_xlabel("% of respondents")
            ax.set_title(f"{q}. {title} (n = {answered})", loc="left", fontsize=11)
            ax.spines[["top", "right"]].set_visible(False)
            for i, v in enumerate(vals[::-1]):
                ax.text(v + 1, i, f"{v:.0f}%", va="center", fontsize=9)
            ax.set_xlim(0, max(vals) * 1.18)
            fig.tight_layout()
            fig.savefig(os.path.join(out_dir, f"{q}.png"), dpi=150)
            plt.close(fig)

    print("Paste into the report's Results table:\n")
    print("| # | Main result (share of respondents) |\n| --- | --- |")
    for q, line in summary:
        print(f"| {q} | {line} |")
    if plt:
        print(f"\nCharts saved in {out_dir}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Usage: python -m tools.analyze_survey responses.csv")
    main(sys.argv[1])
