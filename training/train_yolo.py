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
    for f, out in [("results.png", "yolo_training_curves.png"), ("confusion_matrix_normalized.png", "yolo_confusion.png"),
                   ("BoxPR_curve.png", "yolo_pr_curve.png"), ("PR_curve.png", "yolo_pr_curve.png"), ("val_batch0_pred.jpg", "yolo_val_predictions.jpg")]:
        if os.path.exists(os.path.join(run, f)):
            shutil.copy(os.path.join(run, f), os.path.join(figs, out))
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
