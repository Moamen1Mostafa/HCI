"""
Train OUR restaurant object detector with Ultralytics YOLO11 (Lab 8: "Train your own model").

    python -m training.prepare_yolo_dataset --train 2000 --val 400 --synthetic 600
    python -m training.train_yolo --epochs 60            (or on Colab: training/train_yolo.ipynb)

Honest note: we START from the COCO-pretrained yolo11s.pt backbone (transfer learning, as the
YOLO training pipeline in Lab 8 does) and fine-tune ALL layers on our 10-class restaurant dataset,
which includes a class COCO does not have ("menu card", our AR table card). The validation images
come from COCO val2017, which the pretrained weights were not trained on.
Outputs: models/yolo_restaurant.pt, reports/figures/yolo_*.png, reports/metrics/yolo_restaurant.json
"""
import argparse
import json
import os
import shutil

from common.protocol import ROOT
from training.metrics import save_metrics

DATA = os.path.join(ROOT, "datasets", "yolo_restaurant", "data.yaml")


def export_figures(run, figs):
    """Copies Ultralytics' plots (PNG or SVG depending on the version) and draws our own curves from results.csv."""
    for stem, out in [("results", "yolo_results"), ("confusion_matrix_normalized", "yolo_confusion"),
                      ("BoxPR_curve", "yolo_pr_curve"), ("PR_curve", "yolo_pr_curve"), ("BoxF1_curve", "yolo_f1_curve")]:
        for ext in (".png", ".svg"):
            if os.path.exists(os.path.join(run, stem + ext)):
                shutil.copy(os.path.join(run, stem + ext), os.path.join(figs, out + ext))
    for f in ("val_batch0_pred.jpg", "val_batch1_pred.jpg", "val_batch0_labels.jpg"):
        if os.path.exists(os.path.join(run, f)):
            shutil.copy(os.path.join(run, f), os.path.join(figs, "yolo_" + f))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import pandas as pd
    r = pd.read_csv(os.path.join(run, "results.csv"))
    r.columns = [c.strip() for c in r.columns]
    fig, ax = plt.subplots(1, 3, figsize=(13, 3.6))
    for c in ("train/box_loss", "train/cls_loss", "val/box_loss", "val/cls_loss"):
        if c in r:
            ax[0].plot(r["epoch"], r[c], label=c)
    ax[0].set_title("Losses"); ax[0].legend(fontsize=8)
    for c in ("metrics/precision(B)", "metrics/recall(B)"):
        if c in r:
            ax[1].plot(r["epoch"], r[c], label=c.split("/")[1])
    ax[1].set_title("Precision / recall (val)"); ax[1].legend(fontsize=8)
    for c in ("metrics/mAP50(B)", "metrics/mAP50-95(B)"):
        if c in r:
            ax[2].plot(r["epoch"], r[c], label=c.split("/")[1])
    ax[2].set_title("mAP (val)"); ax[2].legend(fontsize=8)
    for x in ax:
        x.set_xlabel("epoch"); x.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(os.path.join(figs, "yolo_training_curves.png"), dpi=130)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--model", default="yolo11s.pt")
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--batch", type=int, default=16)
    a = ap.parse_args()
    from ultralytics import YOLO
    model = YOLO(a.model)
    res = model.train(data=DATA, epochs=a.epochs, imgsz=a.imgsz, batch=a.batch, project=os.path.join(ROOT, "runs"),
                      name="yolo_restaurant", exist_ok=True, patience=20, seed=484, workers=4, cos_lr=True, plots=True)
    run = os.path.join(ROOT, "runs", "yolo_restaurant")
    best = os.path.join(run, "weights", "best.pt")
    shutil.copy(best, os.path.join(ROOT, "models", "yolo_restaurant.pt"))
    figs = os.path.join(ROOT, "reports", "figures")
    export_figures(run, figs)
    # final validation of the best weights, per class
    m = YOLO(best)
    v = m.val(data=DATA, imgsz=a.imgsz, project=os.path.join(ROOT, "runs"), name="yolo_restaurant_val", exist_ok=True)
    names = m.names
    per = {names[c]: {"mAP50": round(float(v.box.ap50[i]), 3), "mAP50-95": round(float(v.box.ap[i]), 3)}
           for i, c in enumerate(v.box.ap_class_index)}
    save_metrics("yolo_restaurant", {
        "model": f"Ultralytics YOLO11 ({a.model} COCO-pretrained backbone, fine-tuned on our data)",
        "dataset": "COCO 2017 restaurant subset (9 classes) + synthetic OLIVE table-card images (menu card)",
        "epochs": a.epochs, "imgsz": a.imgsz,
        "precision": round(float(v.box.mp), 4), "recall": round(float(v.box.mr), 4),
        "mAP50": round(float(v.box.map50), 4), "mAP50-95": round(float(v.box.map), 4), "per_class": per})
    print(json.dumps(per, indent=1))


if __name__ == "__main__":
    main()
