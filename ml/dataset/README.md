# Dataset: Chest X-Ray Images (Pneumonia)

MedSecure AI is trained on the public, labelled **Chest X-Ray Images (Pneumonia)** dataset
(Kermany, Zhang & Goldbaum, *Cell* 2018; Kaggle mirror by Paul Mooney).

* Kaggle: https://www.kaggle.com/datasets/paultimothymooney/chest-xray-pneumonia
* 5,863 paediatric anterior-posterior chest radiographs (JPEG), labelled NORMAL / PNEUMONIA
* Licence: CC BY 4.0

## Download

Option A: Kaggle CLI (needs `~/.kaggle/kaggle.json` from your Kaggle account settings):

```powershell
pip install kaggle
kaggle datasets download -d paultimothymooney/chest-xray-pneumonia -p ml/dataset
Expand-Archive ml/dataset/chest-xray-pneumonia.zip -DestinationPath ml/dataset
```

Option B: download the zip in the browser and extract it here.

The expected layout is (remove the nested duplicate `chest_xray/chest_xray` and `__MACOSX` folders if present):

```
ml/dataset/chest_xray/
  train/NORMAL  train/PNEUMONIA
  val/NORMAL    val/PNEUMONIA
  test/NORMAL   test/PNEUMONIA
```

## How the splits are used (leakage control)

| Split | Use |
|---|---|
| `train/` + `val/` | Merged, then split **by patient** (StratifiedGroupKFold, ~15 % validation). The patient ID is parsed from file names (`person123_bacteria_4.jpeg`, `IM-0115-0001.jpeg`). |
| `test/` | **Only** read by `ml/evaluation/evaluate.py` for the final, independent metrics. Never used for training, early stopping or model selection. |

The dataset is git-ignored and never committed.
