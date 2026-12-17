"""
Shared evaluation helpers for every model we train: accuracy, per-class report,
confusion-matrix figure and a JSON metrics file in reports/.
"""
import json
import os

import numpy as np

from common.protocol import ROOT

FIG_DIR = os.path.join(ROOT, "reports", "figures")
MET_DIR = os.path.join(ROOT, "reports", "metrics")


def confusion(y_true, y_pred, labels):
    idx = {l: i for i, l in enumerate(labels)}
    cm = np.zeros((len(labels), len(labels)), dtype=int)
    for t, p in zip(y_true, y_pred):
        if t in idx and p in idx:
            cm[idx[t], idx[p]] += 1
    return cm


def report(y_true, y_pred, labels):
    cm = confusion(y_true, y_pred, labels)
    acc = float(np.trace(cm) / max(cm.sum(), 1))
    per = {}
    for i, l in enumerate(labels):
        tp = cm[i, i]
        prec = tp / max(cm[:, i].sum(), 1)
        rec = tp / max(cm[i, :].sum(), 1)
        f1 = 2 * prec * rec / max(prec + rec, 1e-9)
        per[l] = {"precision": round(float(prec), 3), "recall": round(float(rec), 3), "f1": round(float(f1), 3), "support": int(cm[i, :].sum())}
    macro_f1 = float(np.mean([v["f1"] for v in per.values()]))
    return {"accuracy": round(acc, 4), "macro_f1": round(macro_f1, 4), "n": int(cm.sum()), "per_class": per, "confusion": cm.tolist(), "labels": labels}


def plot_confusion(cm, labels, title, filename, normalize=True):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    cm = np.asarray(cm, dtype=float)
    show = cm / np.maximum(cm.sum(axis=1, keepdims=True), 1) if normalize else cm
    n = len(labels)
    fig, ax = plt.subplots(figsize=(max(4, 0.6 * n + 2), max(3.5, 0.55 * n + 1.5)))
    im = ax.imshow(show, cmap="Greens", vmin=0, vmax=1 if normalize else None)
    ax.set_xticks(range(n), labels, rotation=45, ha="right")
    ax.set_yticks(range(n), labels)
    ax.set_xlabel("Predicted")
    ax.set_ylabel("True")
    ax.set_title(title)
    for i in range(n):
        for j in range(n):
            if cm[i, j]:
                ax.text(j, i, f"{show[i, j]:.2f}" if normalize else int(cm[i, j]), ha="center", va="center",
                        color="white" if show[i, j] > 0.55 * (show.max() or 1) else "black", fontsize=8)
    fig.colorbar(im, ax=ax, fraction=0.046)
    fig.tight_layout()
    os.makedirs(FIG_DIR, exist_ok=True)
    path = os.path.join(FIG_DIR, filename)
    fig.savefig(path, dpi=140)
    plt.close(fig)
    return path


def save_metrics(name, data):
    os.makedirs(MET_DIR, exist_ok=True)
    path = os.path.join(MET_DIR, name + ".json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    print(f"[metrics] {path}")
    return path
