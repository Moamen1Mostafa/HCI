"""
Train the face-identification model (rubric item 6).

    python -m tools.enroll_face --name Moamen        # each team member: ~40 webcam photos -> datasets/faces/<name>/
    python -m training.train_face                    # encodings + SVM + unknown threshold -> models/face_model.pkl
    python -m training.train_face --purge-photos     # same, then delete the raw photos (privacy: keep encodings only)

Method (Lab 6): Haar cascade detection -> face_recognition 128-d encoding -> our classifier:
  * a linear SVM trained on the encodings of the enrolled people (who is it?)
  * a distance threshold to the nearest enrolled encoding, tuned on validation data, to reject
    strangers as "unknown"
Data
  * known people: datasets/faces/<name>/*.jpg (our team). If fewer than 2 people are enrolled yet,
    6 people from LFW with many photos stand in as "known" so the pipeline can be trained and evaluated.
  * unknown people: LFW (Labeled Faces in the Wild, Huang et al. 2007) people that are NOT in the known set,
    split by person into a validation half (threshold tuning) and a test half.
Split: known photos 60 % train / 20 % validation / 20 % test per person.
"""
import argparse
import glob
import io
import os
import pickle
import random
import shutil
import time

import cv2
import numpy as np
import pandas as pd
from PIL import Image

from common.protocol import ROOT
from services.face_features import FaceModel, encode
from training.metrics import plot_confusion, report, save_metrics

FACES = os.path.join(ROOT, "datasets", "faces")
OUT = os.path.join(ROOT, "models", "face_model.pkl")
random.seed(484)
np.random.seed(484)


def lfw():
    df = pd.read_parquet(os.path.join(ROOT, "datasets", "raw", "lfw.parquet"))
    return df


def img_from_bytes(b):
    return cv2.cvtColor(np.array(Image.open(io.BytesIO(b)).convert("RGB")), cv2.COLOR_RGB2BGR)


def encode_many(images, tag):
    out, t0 = [], time.time()
    for i, im in enumerate(images):
        out.append(encode(im))
        if (i + 1) % 100 == 0:
            print(f"  {tag}: {i + 1}/{len(images)} ({time.time() - t0:.0f}s)")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--purge-photos", action="store_true")
    ap.add_argument("--per-person", type=int, default=50)
    ap.add_argument("--unknown", type=int, default=600)
    a = ap.parse_args()

    team = {os.path.basename(d): sorted(glob.glob(os.path.join(d, "*.jpg")) + glob.glob(os.path.join(d, "*.png")))
            for d in glob.glob(os.path.join(FACES, "*")) if os.path.isdir(d)}
    team = {k: v for k, v in team.items() if len(v) >= 5}
    df = lfw()
    counts = df["label"].value_counts()
    known = {}
    source = "team enrolment (datasets/faces)"
    for name, files in team.items():
        known[name] = [cv2.imread(f) for f in files]
    if len(known) < 2:
        source = "LFW stand-in identities (team not enrolled yet)" + (f" + {list(known)}" if known else "")
        for lab in counts[counts >= 40].index[:6]:
            rows = df[df.label == lab].sample(frac=1, random_state=1).head(a.per_person)
            known[f"lfw_{lab}"] = [img_from_bytes(r["bytes"]) for r in rows["image"]]
    lfw_known = {int(k[4:]) for k in known if k.startswith("lfw_")}
    others = df[~df.label.isin(lfw_known)]
    people = others["label"].unique()
    np.random.shuffle(people)
    unk_val_people, unk_test_people = set(people[: len(people) // 2]), set(people[len(people) // 2:])
    unk_val = others[others.label.isin(unk_val_people)].groupby("label").head(1).head(a.unknown // 2)
    unk_test = others[others.label.isin(unk_test_people)].groupby("label").head(1).head(a.unknown // 2)
    print(f"known people: {len(known)} ({source}); unknown: {len(unk_val)} val + {len(unk_test)} test faces")

    # ---- encodings ----
    split = {"train": ([], []), "val": ([], []), "test": ([], [])}
    for name, imgs in known.items():
        encs = [e for e in encode_many(imgs, name) if e is not None]
        random.shuffle(encs)
        n = len(encs)
        a_, b_ = int(n * 0.6), int(n * 0.8)
        for part, sl in (("train", encs[:a_]), ("val", encs[a_:b_]), ("test", encs[b_:])):
            split[part][0].extend(sl)
            split[part][1].extend([name] * len(sl))
    uv = [e for e in encode_many([img_from_bytes(r["bytes"]) for r in unk_val["image"]], "unknown-val") if e is not None]
    ut = [e for e in encode_many([img_from_bytes(r["bytes"]) for r in unk_test["image"]], "unknown-test") if e is not None]

    Xtr, ytr = np.array(split["train"][0]), split["train"][1]
    model = FaceModel({"encodings": Xtr, "labels": ytr, "threshold": 0.6, "svm": None})
    model.refit()

    # ---- threshold tuning on validation: known val (should be accepted + correct) and unknown val (rejected) ----
    best = (0, 0.6)
    for thr in np.arange(0.30, 0.71, 0.01):
        model.d["threshold"] = thr
        ok_known = np.mean([model.predict(e)[0] == l for e, l in zip(split["val"][0], split["val"][1])])
        ok_unk = np.mean([model.predict(e)[0] == "unknown" for e in uv])
        bal = (ok_known + ok_unk) / 2
        if bal > best[0]:
            best = (bal, float(thr))
    model.d["threshold"] = best[1]
    print(f"threshold {best[1]:.2f} (balanced val accuracy {best[0]:.3f})")

    # ---- test ----
    y_t = split["test"][1] + ["unknown"] * len(ut)
    y_p = [model.predict(e)[0] for e in split["test"][0] + ut]
    labels = sorted(known) + ["unknown"]
    r = report(y_t, y_p, labels)
    kn = [(t, p) for t, p in zip(y_t, y_p) if t != "unknown"]
    closed = np.mean([model.d["svm"].predict([e])[0] == l for e, l in zip(split["test"][0], split["test"][1])]) if model.d["svm"] else None
    far = np.mean([p != "unknown" for t, p in zip(y_t, y_p) if t == "unknown"])
    tar = np.mean([t == p for t, p in kn])
    print(f"TEST  overall {r['accuracy']:.3f} | known identified correctly {tar:.3f} | strangers accepted (FAR) {far:.3f} | "
          f"closed-set SVM {closed:.3f}")
    plot_confusion(r["confusion"], [l.replace("lfw_", "LFW #") for l in labels],
                   f"Face ID (encodings + SVM + threshold {best[1]:.2f})\nacc {r['accuracy']:.2f} · FAR {far:.2f}", "face_id_confusion.png")

    # ---- final model: train + val encodings of the known people ----
    model.d["encodings"] = np.vstack([Xtr, np.array(split["val"][0])]) if split["val"][0] else Xtr
    model.d["labels"] = ytr + split["val"][1]
    final = FaceModel(model.d)
    final.refit()
    final.d["source"] = source
    final.d["trained"] = time.strftime("%Y-%m-%d %H:%M")
    pickle.dump(final.d, open(OUT, "wb"))
    print(f"wrote {OUT}  ({len(final.labels)} encodings, people: {sorted(set(final.labels))})")
    save_metrics("face_id", {"method": "Haar cascade -> face_recognition 128-d encoding -> linear SVM + NN-distance unknown threshold",
                             "known_source": source, "n_known_people": len(known), "threshold": best[1],
                             "test_known_correct_rate": round(float(tar), 4), "test_false_accept_rate": round(float(far), 4),
                             "closed_set_svm_accuracy": round(float(closed), 4) if closed is not None else None,
                             "n_test_known": len(kn), "n_test_unknown": len(ut), **r})
    if a.purge_photos:
        for name in team:
            shutil.rmtree(os.path.join(FACES, name), ignore_errors=True)
        print("raw enrolment photos deleted; only encodings are kept in", OUT)


if __name__ == "__main__":
    main()
