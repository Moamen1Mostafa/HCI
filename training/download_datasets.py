"""
Downloads every public dataset we train on into datasets/raw/ (skips files that are already there).

    python -m training.download_datasets            # all
    python -m training.download_datasets fer lfw    # only some

Sources and licences: datasets/README.md. Datasets are never committed to git.
"""
import os
import sys
import urllib.request
import zipfile

from common.protocol import ROOT

RAW = os.path.join(ROOT, "datasets", "raw")
HF = "https://huggingface.co/datasets"
FILES = {
    "fer": [("fer_train.parquet", f"{HF}/Aaryan333/fer2013_train_publicTest_privateTest/resolve/main/data/train-00000-of-00001-5eab84e1c6a2fc27.parquet"),
            ("fer_publictest.parquet", f"{HF}/Aaryan333/fer2013_train_publicTest_privateTest/resolve/main/data/publicTest-00000-of-00001-f41bb7384b8aad6e.parquet"),
            ("fer_privatetest.parquet", f"{HF}/Aaryan333/fer2013_train_publicTest_privateTest/resolve/main/data/privateTest-00000-of-00001-4b8a0715cf1b7560.parquet")],
    "lfw": [("lfw.parquet", f"{HF}/logasja/lfw/resolve/main/data/train-00000-of-00001.parquet")],
    "dollar": [("dollar_xml.zip", "https://depts.washington.edu/acelab/proj/dollar/xml.zip"),
               ("dollar_mmg.zip", "https://depts.washington.edu/acelab/proj/dollar/mmg.zip")],
    "kth": [(f"kth_{c}.zip", f"https://www.csc.kth.se/cvap/actions/{c}.zip") for c in ("handwaving", "handclapping", "boxing")],
    "coco": [("coco_ann.zip", "http://images.cocodataset.org/annotations/annotations_trainval2017.zip")],
}


def progress(name):
    def hook(blocks, bs, total):
        if total > 0 and blocks % 200 == 0:
            print(f"\r  {name}: {min(100, blocks * bs * 100 // total)} %", end="", flush=True)
    return hook


def main(which):
    os.makedirs(RAW, exist_ok=True)
    for key in which:
        for name, url in FILES[key]:
            path = os.path.join(RAW, name)
            if os.path.exists(path):
                print(f"✓ {name} (already there)")
                continue
            print(f"↓ {name}  <- {url}")
            urllib.request.urlretrieve(url, path + ".part", progress(name))
            os.replace(path + ".part", path)
            print()
    # the $1 / $N XML files are read from datasets/dollar/
    if "dollar" in which:
        out = os.path.join(ROOT, "datasets", "dollar")
        if not os.path.exists(os.path.join(out, "xml_logs")):
            for z in ("dollar_xml.zip", "dollar_mmg.zip"):
                zipfile.ZipFile(os.path.join(RAW, z)).extractall(out)
            print("unzipped $1 and $N MMG into", out)
    print("done. Next: see reports/phase4_technical.md -> Reproducing everything")


if __name__ == "__main__":
    main(sys.argv[1:] or list(FILES))
