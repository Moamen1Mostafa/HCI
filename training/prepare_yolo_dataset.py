"""
Builds our restaurant object-detection dataset in YOLO format (datasets/yolo_restaurant/).

    python -m training.prepare_yolo_dataset --train 2000 --val 400     # COCO subset (downloads only the needed images)
    python -m training.prepare_yolo_dataset --synthetic 500            # + our "menu card" (AR table card) class
    python -m training.prepare_yolo_dataset --own datasets/own_photos  # + our own labelled photos (YOLO txt next to each image)

Classes (10):  cup, bottle, fork, knife, spoon, bowl, cell phone, sandwich, cake, menu card
  * the first 9 come from COCO 2017 (CC BY 4.0, cocodataset.org): we keep ONLY table-top restaurant
    objects, preferring images that also contain a dining table, and convert their boxes to YOLO format.
  * "menu card" is OUR class: the OLIVE / TABLE table card (also the AR image target) pasted with random
    perspective, scale, rotation, blur and lighting onto restaurant photos (training/synthetic_cards.py),
    plus any real photos we label ourselves in Roboflow / labelImg.
Roboflow alternative: training/train_yolo.ipynb can also pull a Roboflow Universe dataset with an API key.
"""
import argparse
import json
import os
import random
import shutil
import threading
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor

from common.protocol import ROOT

RAW = os.path.join(ROOT, "datasets", "raw")
OUT = os.path.join(ROOT, "datasets", "yolo_restaurant")
CLASSES = ["cup", "bottle", "fork", "knife", "spoon", "bowl", "cell phone", "sandwich", "cake", "menu card"]
COCO_IDS = {47: "cup", 44: "bottle", 48: "fork", 49: "knife", 50: "spoon", 51: "bowl", 77: "cell phone", 54: "sandwich", 61: "cake"}
TABLE_ID = 67
random.seed(484)


def annotations(split):
    path = os.path.join(RAW, f"instances_{split}2017.json")
    if not os.path.exists(path):
        print(f"extracting instances_{split}2017.json ...")
        with zipfile.ZipFile(os.path.join(RAW, "coco_ann.zip")) as z, z.open(f"annotations/instances_{split}2017.json") as src, open(path, "wb") as dst:
            shutil.copyfileobj(src, dst)
    print(f"loading {path} ...")
    return json.load(open(path))


def select(ann, n):
    imgs = {i["id"]: i for i in ann["images"]}
    per = {}
    for a in ann["annotations"]:
        per.setdefault(a["image_id"], []).append(a)
    scored = []
    for iid, lst in per.items():
        ours = [a for a in lst if a["category_id"] in COCO_IDS and not a["iscrowd"]]
        if not ours:
            continue
        table = any(a["category_id"] == TABLE_ID for a in lst)
        kinds = len({a["category_id"] for a in ours})
        scored.append((table * 3 + kinds + random.random(), iid, ours))
    scored.sort(reverse=True)
    # keep classes balanced: cap images per "main" class
    chosen, count = [], {c: 0 for c in COCO_IDS}
    cap = max(80, int(n * 0.28))
    for _, iid, ours in scored:
        main = max({a["category_id"] for a in ours}, key=lambda c: -count[c])
        rare = min({a["category_id"] for a in ours}, key=lambda c: count[c])
        if count[rare] >= cap and count[main] >= cap:
            continue
        chosen.append((imgs[iid], ours))
        for c in {a["category_id"] for a in ours}:
            count[c] += 1
        if len(chosen) >= n:
            break
    print("images per class:", {COCO_IDS[k]: v for k, v in count.items()})
    return chosen


def write(split, chosen, coco_split):
    img_dir = os.path.join(OUT, "images", split)
    lab_dir = os.path.join(OUT, "labels", split)
    os.makedirs(img_dir, exist_ok=True)
    os.makedirs(lab_dir, exist_ok=True)
    lock, done = threading.Lock(), [0]

    def job(item):
        info, anns = item
        name = info["file_name"]
        dst = os.path.join(img_dir, name)
        if not os.path.exists(dst):
            for attempt in range(3):
                try:
                    urllib.request.urlretrieve(f"http://images.cocodataset.org/{coco_split}2017/{name}", dst + ".part")
                    os.replace(dst + ".part", dst)
                    break
                except OSError:
                    if attempt == 2:
                        return
        W, H = info["width"], info["height"]
        lines = []
        for a in anns:
            x, y, w, h = a["bbox"]
            if w < 4 or h < 4:
                continue
            c = CLASSES.index(COCO_IDS[a["category_id"]])
            lines.append(f"{c} {(x + w / 2) / W:.6f} {(y + h / 2) / H:.6f} {w / W:.6f} {h / H:.6f}")
        open(os.path.join(lab_dir, os.path.splitext(name)[0] + ".txt"), "w").write("\n".join(lines))
        with lock:
            done[0] += 1
            if done[0] % 200 == 0:
                print(f"  {split}: {done[0]}/{len(chosen)}")

    with ThreadPoolExecutor(16) as ex:
        list(ex.map(job, chosen))


def write_yaml():
    path = os.path.join(OUT, "data.yaml")
    with open(path, "w") as f:
        f.write(f"# OLIVE / TABLE restaurant objects (COCO 2017 subset + our menu card)\npath: {OUT.replace(os.sep, '/')}\n"
                f"train: images/train\nval: images/val\nnames:\n" + "".join(f"  {i}: {c}\n" for i, c in enumerate(CLASSES)))
    print("wrote", path)


def add_own(folder):
    """Own photos labelled in YOLO format (image + same-name .txt using our class ids). 80/20 split."""
    files = [f for f in os.listdir(folder) if f.lower().endswith((".jpg", ".jpeg", ".png"))]
    random.shuffle(files)
    for i, f in enumerate(files):
        split = "val" if i < len(files) * 0.2 else "train"
        shutil.copy(os.path.join(folder, f), os.path.join(OUT, "images", split, "own_" + f))
        txt = os.path.splitext(f)[0] + ".txt"
        if os.path.exists(os.path.join(folder, txt)):
            shutil.copy(os.path.join(folder, txt), os.path.join(OUT, "labels", split, "own_" + txt))
    print(f"added {len(files)} own photos")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", type=int, default=2000)
    ap.add_argument("--val", type=int, default=400)
    ap.add_argument("--synthetic", type=int, default=0, help="number of synthetic menu-card images")
    ap.add_argument("--own", default=None)
    a = ap.parse_args()
    if a.train:
        write("train", select(annotations("train"), a.train), "train")
    if a.val:
        write("val", select(annotations("val"), a.val), "val")
    if a.synthetic:
        from training.synthetic_cards import make
        make(OUT, a.synthetic)
    if a.own:
        add_own(a.own)
    write_yaml()


if __name__ == "__main__":
    main()
