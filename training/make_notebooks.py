"""
Writes the Google Colab notebooks (training/train_yolo.ipynb, training/train_emotion.ipynb).
We trained locally on an RTX 4060; the notebooks let anyone without a GPU reproduce the training.

    python -m training.make_notebooks
"""
import json
import os

from common.protocol import ROOT


def nb(cells):
    return {"nbformat": 4, "nbformat_minor": 5,
            "metadata": {"accelerator": "GPU", "colab": {"provenance": []}, "kernelspec": {"name": "python3", "display_name": "Python 3"}},
            "cells": [{"cell_type": t, "metadata": {}, "source": src.strip("\n").splitlines(True),
                       **({"outputs": [], "execution_count": None} if t == "code" else {})} for t, src in cells]}


def read(path):
    return open(os.path.join(ROOT, path), encoding="utf-8").read()


YOLO = [
    ("markdown", """# OLIVE / TABLE — train our restaurant YOLO11 model (Lab 8: "Train your own model")
Runtime → Change runtime type → **GPU**. The dataset is our COCO-2017 restaurant subset + synthetic OLIVE table cards
(built by `training/prepare_yolo_dataset.py`). Option B pulls a Roboflow Universe dataset instead.
We start from the COCO-pretrained `yolo11s.pt` backbone and fine-tune all layers on our 10 classes."""),
    ("code", """from google.colab import drive
drive.mount('/content/gdrive')
!pip -q install ultralytics roboflow"""),
    ("markdown", "## Option A — our dataset\nZip `datasets/yolo_restaurant` on the laptop and put `yolo_restaurant.zip` in `MyDrive/HCI/`."),
    ("code", """!unzip -q -o /content/gdrive/MyDrive/HCI/yolo_restaurant.zip -d /content/
import re
y = open('/content/yolo_restaurant/data.yaml').read()
y = re.sub(r'path: .*', 'path: /content/yolo_restaurant', y)
open('/content/yolo_restaurant/data.yaml', 'w').write(y)
DATA = '/content/yolo_restaurant/data.yaml'"""),
    ("markdown", "## Option B — a Roboflow Universe dataset (needs your free API key)"),
    ("code", """# from roboflow import Roboflow
# rf = Roboflow(api_key="YOUR_KEY")
# ds = rf.workspace("WORKSPACE").project("PROJECT").version(1).download("yolov11")
# DATA = ds.location + '/data.yaml'"""),
    ("markdown", "## Train"),
    ("code", """from ultralytics import YOLO
model = YOLO('yolo11s.pt')                      # COCO-pretrained backbone (transfer learning)
results = model.train(data=DATA, epochs=60, imgsz=640, batch=16, cos_lr=True, patience=20, seed=484,
                      project='/content/runs', name='yolo_restaurant', exist_ok=True)"""),
    ("code", """from IPython.display import Image, display
for f in ['results.png', 'confusion_matrix_normalized.png', 'BoxPR_curve.png', 'val_batch0_pred.jpg']:
    display(Image(f'/content/runs/yolo_restaurant/{f}', width=900))
m = YOLO('/content/runs/yolo_restaurant/weights/best.pt')
v = m.val(data=DATA)
print('mAP50', v.box.map50, 'mAP50-95', v.box.map)"""),
    ("code", """!cp /content/runs/yolo_restaurant/weights/best.pt /content/gdrive/MyDrive/HCI/yolo_restaurant.pt
# -> copy it to models/yolo_restaurant.pt in the project"""),
]

EMO = [
    ("markdown", """# OLIVE / TABLE — train OUR facial-expression CNN on FER-2013
Runtime → **GPU**. Official split: Training → train, PublicTest → validation, PrivateTest → final test.
Same code as `training/train_emotion.py` / `services/emotion_model.py` (we got 71.8 % on PrivateTest)."""),
    ("code", """!pip -q install pandas pyarrow
import os
os.makedirs('/content/olive/datasets/raw', exist_ok=True); os.makedirs('/content/olive/models', exist_ok=True)
os.makedirs('/content/olive/reports/figures', exist_ok=True); os.makedirs('/content/olive/reports/metrics', exist_ok=True)
base = 'https://huggingface.co/datasets/Aaryan333/fer2013_train_publicTest_privateTest/resolve/main/data/'
for split, f in [('train', 'train-00000-of-00001-5eab84e1c6a2fc27.parquet'),
                 ('publictest', 'publicTest-00000-of-00001-f41bb7384b8aad6e.parquet'),
                 ('privatetest', 'privateTest-00000-of-00001-4b8a0715cf1b7560.parquet')]:
    !wget -q -O /content/olive/datasets/raw/fer_{split}.parquet {base + f}"""),
    ("markdown", "## Project code (copied from the repository)"),
    ("code", "import os, sys\nos.makedirs('/content/olive/services', exist_ok=True); os.makedirs('/content/olive/training', exist_ok=True); os.makedirs('/content/olive/common', exist_ok=True)\n"
             "open('/content/olive/common/__init__.py','w').write(''); open('/content/olive/services/__init__.py','w').write(''); open('/content/olive/training/__init__.py','w').write('')\n"
             "open('/content/olive/common/protocol.py','w').write(\"ROOT = '/content/olive'\\n\")\nsys.path.insert(0, '/content/olive')"),
    ("code", "%%writefile /content/olive/services/emotion_model.py\n" + read("services/emotion_model.py")),
    ("code", "%%writefile /content/olive/training/metrics.py\n" + read("training/metrics.py")),
    ("code", "%%writefile /content/olive/training/train_emotion.py\n" + read("training/train_emotion.py")),
    ("markdown", "## Train (about 15 minutes on a T4)"),
    ("code", "%cd /content/olive\n!python -m training.train_emotion --epochs 60"),
    ("code", """from IPython.display import Image, display
display(Image('/content/olive/reports/figures/emotion_training_curves.png'))
display(Image('/content/olive/reports/figures/emotion_confusion.png'))
from google.colab import files
files.download('/content/olive/models/emotion_cnn.pt')   # -> models/emotion_cnn.pt in the project"""),
]

if __name__ == "__main__":
    for name, cells in [("train_yolo.ipynb", YOLO), ("train_emotion.ipynb", EMO)]:
        path = os.path.join(ROOT, "training", name)
        json.dump(nb(cells), open(path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        print("wrote", path)
