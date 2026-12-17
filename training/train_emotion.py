"""
Train OUR facial-expression CNN on FER-2013 (rubric item 7).

    python -m training.train_emotion --epochs 60          (local GPU; Colab: training/train_emotion.ipynb)

Dataset: FER-2013 (Goodfellow et al., 2013; Kaggle "Challenges in Representation Learning"),
35,887 grayscale 48x48 faces, 7 emotions. We use the OFFICIAL split:
    Training (28,709) -> train,  PublicTest (3,589) -> validation (model selection),
    PrivateTest (3,589) -> final test (reported once).
Training: AdamW + OneCycle LR, label smoothing 0.1, mixed precision, augmentation
(random crop with padding, horizontal flip, rotation +-10 deg, brightness/contrast).
Outputs: models/emotion_cnn.pt (+ .onnx), reports/metrics/emotion_cnn.json,
         reports/figures/emotion_training_curves.png, reports/figures/emotion_confusion.png
"""
import argparse
import io
import os
import time

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image

from common.protocol import ROOT
from services.emotion_model import EMOTIONS, EmotionCNN
from training.metrics import plot_confusion, report, save_metrics

RAW = os.path.join(ROOT, "datasets", "raw")
OUT = os.path.join(ROOT, "models", "emotion_cnn.pt")


def load_split(name):
    df = pd.read_parquet(os.path.join(RAW, f"fer_{name}.parquet"))
    cols = list(df.columns)
    if "pixels" in cols:
        X = np.stack([np.array(p.split(), dtype=np.uint8).reshape(48, 48) for p in df["pixels"]])
    else:
        icol = next(c for c in cols if "image" in c.lower() or "img" in c.lower())
        def dec(v):
            b = v["bytes"] if isinstance(v, dict) else v
            return np.array(Image.open(io.BytesIO(b)).convert("L").resize((48, 48)))
        X = np.stack([dec(v) for v in df[icol]])
    ycol = next(c for c in cols if c.lower() in ("label", "emotion", "labels"))
    y = df[ycol].to_numpy().astype(np.int64)
    return X, y


def augment(x):
    """x: B x 1 x 48 x 48 float tensor on GPU."""
    B = x.shape[0]
    # random crop with 4-pixel padding
    x = F.pad(x, (4, 4, 4, 4), mode="reflect")
    i, j = np.random.randint(0, 9, 2)
    x = x[:, :, i:i + 48, j:j + 48]
    # horizontal flip for half of the batch
    flip = torch.rand(B, device=x.device) < 0.5
    x = torch.where(flip[:, None, None, None], x.flip(3), x)
    # small rotation
    ang = (torch.rand(B, device=x.device) - 0.5) * (20 * np.pi / 180)
    cos, sin = torch.cos(ang), torch.sin(ang)
    theta = torch.stack([torch.stack([cos, -sin, torch.zeros_like(cos)], 1), torch.stack([sin, cos, torch.zeros_like(cos)], 1)], 1)
    x = F.grid_sample(x, F.affine_grid(theta, x.shape, align_corners=False), padding_mode="border", align_corners=False)
    # brightness / contrast
    x = (x - 0.5) * (0.8 + 0.4 * torch.rand(B, 1, 1, 1, device=x.device)) + 0.5 + 0.1 * (torch.rand(B, 1, 1, 1, device=x.device) - 0.5)
    return x.clamp(0, 1)


@torch.no_grad()
def predict(model, X, dev, bs=512, tta=True):
    model.eval()
    out = []
    for k in range(0, len(X), bs):
        xb = torch.from_numpy(X[k:k + bs]).float().div(255).unsqueeze(1).to(dev)
        p = F.softmax(model(xb), 1)
        if tta:
            p = (p + F.softmax(model(xb.flip(3)), 1)) / 2
        out.append(p.cpu())
    return torch.cat(out).numpy()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=60)
    ap.add_argument("--bs", type=int, default=128)
    ap.add_argument("--lr", type=float, default=3e-3)
    a = ap.parse_args()
    torch.manual_seed(484)
    np.random.seed(484)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    Xtr, ytr = load_split("train")
    Xva, yva = load_split("publictest")
    Xte, yte = load_split("privatetest")
    print(f"train {len(Xtr)}  val {len(Xva)}  test {len(Xte)}  device {dev}")
    print("class counts (train):", dict(zip(EMOTIONS, np.bincount(ytr, minlength=7).tolist())))

    model = EmotionCNN().to(dev)
    print(f"parameters: {sum(p.numel() for p in model.parameters()) / 1e6:.2f} M")
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=1e-4)
    steps = (len(Xtr) + a.bs - 1) // a.bs
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=a.lr, epochs=a.epochs, steps_per_epoch=steps, pct_start=0.2)
    scaler = torch.amp.GradScaler(enabled=dev == "cuda")
    crit = nn.CrossEntropyLoss(label_smoothing=0.1)
    Xtr_t = torch.from_numpy(Xtr).float().div(255).unsqueeze(1).to(dev)
    ytr_t = torch.from_numpy(ytr).to(dev)
    hist, best, t0 = [], 0.0, time.time()
    for ep in range(a.epochs):
        model.train()
        perm = torch.randperm(len(Xtr_t), device=dev)
        tot, correct, n = 0.0, 0, 0
        for k in range(steps):
            idx = perm[k * a.bs:(k + 1) * a.bs]
            xb, yb = augment(Xtr_t[idx]), ytr_t[idx]
            with torch.autocast(dev, enabled=dev == "cuda"):
                logits = model(xb)
                loss = crit(logits, yb)
            opt.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.step(opt)
            scaler.update()
            sched.step()
            tot += loss.item() * len(idx)
            correct += (logits.argmax(1) == yb).sum().item()
            n += len(idx)
        pva = predict(model, Xva, dev, tta=False)
        va_acc = float((pva.argmax(1) == yva).mean())
        va_loss = float(F.nll_loss(torch.log(torch.from_numpy(pva) + 1e-9), torch.from_numpy(yva)))
        hist.append({"epoch": ep + 1, "train_loss": tot / n, "train_acc": correct / n, "val_loss": va_loss, "val_acc": va_acc})
        if va_acc > best:
            best = va_acc
            torch.save({"state_dict": model.state_dict(), "classes": EMOTIONS, "val_acc": va_acc, "epoch": ep + 1,
                        "input": "1x48x48 grayscale 0..1", "dataset": "FER-2013"}, OUT)
        print(f"epoch {ep + 1:3d}/{a.epochs}  loss {tot / n:.3f}  train acc {correct / n:.3f}  val acc {va_acc:.3f}  best {best:.3f}  ({time.time() - t0:.0f}s)")

    # ---- final evaluation of the best checkpoint on the held-out PrivateTest split ----
    ck = torch.load(OUT, map_location=dev, weights_only=False)
    model.load_state_dict(ck["state_dict"])
    pte = predict(model, Xte, dev, tta=True)
    r = report([EMOTIONS[i] for i in yte], [EMOTIONS[i] for i in pte.argmax(1)], EMOTIONS)
    print(f"TEST (PrivateTest) accuracy {r['accuracy']:.4f}  macro-F1 {r['macro_f1']:.4f}")
    plot_confusion(r["confusion"], EMOTIONS, f"Our emotion CNN on FER-2013 PrivateTest · acc {r['accuracy']:.3f}", "emotion_confusion.png")
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    h = pd.DataFrame(hist)
    fig, ax = plt.subplots(1, 2, figsize=(10, 3.6))
    ax[0].plot(h.epoch, h.train_loss, label="train"); ax[0].plot(h.epoch, h.val_loss, label="validation"); ax[0].set_title("Loss")
    ax[1].plot(h.epoch, h.train_acc, label="train (augmented)"); ax[1].plot(h.epoch, h.val_acc, label="validation"); ax[1].set_title("Accuracy")
    for x in ax:
        x.set_xlabel("epoch"); x.legend(); x.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(os.path.join(ROOT, "reports", "figures", "emotion_training_curves.png"), dpi=130)
    h.to_csv(os.path.join(ROOT, "reports", "metrics", "emotion_history.csv"), index=False)
    try:
        model.eval().cpu()
        torch.onnx.export(model, torch.zeros(1, 1, 48, 48), OUT.replace(".pt", ".onnx"), input_names=["face"], output_names=["logits"],
                          dynamic_axes={"face": {0: "batch"}}, opset_version=17)
    except Exception as e:
        print("ONNX export skipped:", e)
    save_metrics("emotion_cnn", {"dataset": "FER-2013 (official Training / PublicTest / PrivateTest split)",
                                 "model": "EmotionCNN (services/emotion_model.py), trained from scratch",
                                 "epochs": a.epochs, "best_epoch": ck["epoch"], "val_acc_best": round(ck["val_acc"], 4),
                                 "test_tta": "horizontal flip averaging", "train_time_s": round(time.time() - t0),
                                 "device": torch.cuda.get_device_name(0) if dev == "cuda" else "cpu", **r})


if __name__ == "__main__":
    main()
