# Inspection notes (what was checked before building this workspace)

Inspected (read-only): Stage 3 `local_workflow` scripts and guides, Stage 3 labeling guide and `source_video_inventory.csv`, Stage 2 `segment_training_template.csv` and training guide, Stage 4 `training_guide.md`, `train_segment_ranker.py` (gate and expected columns), `common.py` and the validator output format.

## Findings and what this workspace does about them
| # | Finding | Handling |
|---|---|---|
| 1 | The Stage 2 annotation template uses **1-5 scales** and different column names, while the Stage 3 labeling guide and Stage 4 trainer use **0-10** scales and Stage 3 names. | Superseded. This workspace's sheet uses the Stage 3/4 schema only; the annotation guide says so. |
| 2 | The Stage 3 queue builder and validator only accept videos from the Stage 2 cleaned dataset and hard-code YouTube links, so **your own local video files could not be used**. | New **video registry** (dataset-matched and local videos), file-path based viewing, URL only when one exists. |
| 3 | Candidate generation required transcripts; there was no way to find candidates in videos without text. | Optional local transcription, optional audio-peak windows, manual marks, and real creator chapters for registered videos. |
| 4 | Transcript origin was not recorded (creator captions vs machine). | Every transcript has a `.meta.json`; the queue carries `transcript_origin`. |
| 5 | Nothing prevented sample or synthetic rows from entering real training data. | The validator rejects SAMPLE_/SYN segment IDs and test/synthetic-looking annotator names; testing-only output is stamped. |
| 6 | There was no single place to see progress against the thresholds. | `progress_report.py` and `PROGRESS_REPORT.md`, computed from existing files only. |
| 7 | The Stage 4 gate (200 / 30 videos / 3 classes / 15 per class) matches your targets. | Kept identical in `config\targets.json`; change both together if you change them. |

## Decisions
- Separate folder; no earlier file was modified in this step. Scripts here are adapted copies of the Stage 3 scripts plus new ones.
- All judgment fields stay blank until a human fills them. Cue words, loudness and creator chapters are **sampling aids**, not evidence of quality.
- Output schema stays compatible with `train_segment_ranker.py` (verified in an earlier synthetic end-to-end run with the Stage 3 validator; the workspace validator keeps the same output columns and adds `transcript_origin` and `video_file`).
