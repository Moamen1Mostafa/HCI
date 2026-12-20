# Datasets

Nothing in this folder is committed to git, except this file. Download everything with:

```bash
python -m training.download_datasets      # -> datasets/raw/
```

| Used for | Dataset | Source | Licence / terms | How we use it |
|---|---|---|---|---|
| Emotion CNN | **FER-2013** (Goodfellow et al., 2013): 35,887 faces, 48×48, 7 emotions | Kaggle "Challenges in Representation Learning"; parquet mirror: huggingface.co/datasets/Aaryan333/fer2013_train_publicTest_privateTest | research / educational use (Kaggle competition data) | official split: Training → train, PublicTest → validation, PrivateTest → test |
| YOLO | **COCO 2017** restaurant subset (cup, bottle, fork, knife, spoon, bowl, cell phone, sandwich, cake) | cocodataset.org (annotations zip + individual images) | annotations **CC BY 4.0**; images from Flickr under their own licences | 1,836 train images (train2017) + 400 val images (val2017), boxes converted to YOLO format |
| YOLO, "menu card" | our **OLIVE / TABLE table card**, synthetically composited (600 images) | `tools/make_table_card.py`, `training/synthetic_cards.py` | ours | + real photos of the printed card labelled in Roboflow / labelImg (`--own`) |
| YOLO, optional | a Roboflow Universe food / tableware dataset | universe.roboflow.com (needs a free API key) | per dataset (usually CC BY 4.0); record it here if used | cell ready in `training/train_yolo.ipynb` |
| Drawn gestures | **$1 Unistroke** dataset (Wobbrock, Wilson & Li, UIST 2007) | depts.washington.edu/acelab/proj/dollar/ | free for research / education (UW ACE Lab) | circle, check, x, triangle; users s02–s08 templates, s09–s11 test |
| Drawn gestures | **$N MMG** multistroke dataset (Anthony & Wobbrock, GI 2012) | depts.washington.edu/acelab/proj/dollar/ | free for research / education (UW ACE Lab) | X, line → x, swipes; 14 users templates, 6 users test |
| Object actions | $1 "circle" samples + generated shake / lift trajectories + our recordings | as above; `tools/record_object_actions.py` | — | `training/train_object_actions.py` |
| Skeleton actions | **KTH Human Actions** (Schuldt, Laptev & Caputo, ICPR 2004): handwaving, handclapping, boxing | csc.kth.se/cvap/actions/ | free for research / education (cite the paper) | 25 people × 4 scenarios; people 1–16 templates, 17–25 test |
| Skeleton actions | our clips per class | `tools/record_har.py` → `datasets/har/<class>/<person>_<n>.mp4` | ours | merged with KTH |
| Face ID, "unknown" class | **LFW**, Labeled Faces in the Wild (Huang et al., 2007) | vis-www.cs.umass.edu/lfw (parquet mirror: huggingface.co/datasets/logasja/lfw) | research use | strangers for threshold tuning and testing; strangers only; the known people are our 5 enrolled team members |
| Face ID, known people | our team's enrolment photos | `tools/enroll_face.py` → `datasets/faces/<name>/` | ours (consent) | deleted after training with `--purge-photos`; only encodings are kept |
| Gaze | our calibration recordings (eye crops + screen points) | tablet calibration screen → `datasets/gaze/*.npz` | ours | per-user models; can be pooled into a general model |
| Gaze heatmap example | `labs/data-6.csv` (Lab 7), 48,993 `x, y` points on a 1440×900 screen | course lab files | course material | rendered with `tools/gaze_heatmap.py` |
