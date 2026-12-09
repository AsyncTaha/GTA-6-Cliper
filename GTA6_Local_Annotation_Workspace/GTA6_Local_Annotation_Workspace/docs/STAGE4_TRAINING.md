# Stage 4 training instructions (after labeling)

Training is **not possible until your labels meet the thresholds**; the trainer refuses to run before that. Never train on `SAMPLE_`/synthetic rows or on any output carrying `SYNTHETIC_TEST_OUTPUT_DO_NOT_TRAIN.txt`.

## Prerequisites
1. `python scripts\progress_report.py` shows **READY** (200+ graded segments from 30+ videos, 3+ classes, 15+ per class; 400+ is the ideal) and `work\labeled_output\annotation_report.md` shows no circularity warning and, ideally, agreement from a second annotator.
2. `pip install -r ..\GTA6_Clip_Ranking_Model\requirements.txt`

## Train
```
cd ..\GTA6_Clip_Ranking_Model\code
python train_segment_ranker.py --segments ..\..\GTA6_Local_Annotation_Workspace\work\labeled_output\segment_intelligence_labeled.csv --out ..\model --eval-out ..\evaluation
```
The trainer: keeps graded rows with evidence tier E1-E3; applies its own sufficiency gate; checks rubric circularity; splits by source video (held-out test + grouped cross-validation); compares ridge, random forest, extra trees and gradient boosting against a rubric baseline and a constant baseline; evaluates the test set once; and writes `model.joblib`, `model_metadata.json`, `evaluation_metrics.json`, `model_comparison.csv`, `confusion_matrix.csv`, `feature_importance.csv`, `split_assignments.csv`. Exit code 2 means the data is insufficient (read `training_status.json`).

## Reading the results honestly
- Compare the chosen model with the **rubric baseline** on the same test rows; if it does not beat it, it adds nothing.
- Look at the confidence interval for test Spearman, not just the point value; with a few hundred rows it will be wide.
- Check per-category behavior and class counts yourself; check `feature_importance.csv` for plausibility (importance is association, not cause).
- The score estimates clip quality **as your annotators defined it**; it is not a probability of going viral or a prediction of views.
- If you add labels later, rerun validation and training; labels and metrics change as data is added.

## Try it locally (still no integration)
```
python rank_candidates.py --input <candidates.csv> --output ranked.csv
```
See `..\GTA6_Clip_Ranking_Model\inference_guide.md`. Stage 5 integration is separate and not part of this workspace.
