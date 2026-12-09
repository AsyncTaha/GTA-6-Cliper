# Workflow: from your files to labeled segments

All commands run in PowerShell from the workspace folder. Every script prints what it did; nothing runs unless you run it.

## Step 0 - Put files in `inputs\`
- `inputs\videos\` - local video files. If a video is in the Stage 2 dataset, include its 11-character YouTube ID in the file name (`ID.mp4` or `Title [ID].mp4`) so it links to the dataset row (title, creator, URL, duration). Other files are registered as **local videos** (`local_<hash>`).
- `inputs\transcripts\` - transcript files named like the video: `.srt`, `.vtt`, `.json` (list of `{text,start,duration}`) or `.txt` with `[hh:mm:ss] text` lines.
- `inputs\manual_marks\manual_marks.csv` (optional) - moments you already know about: `video_key,start_seconds,end_seconds,note` (see `templates\manual_marks_TEMPLATE.csv`; the `video_key` is the ID or `local_...` key from `work\video_registry.csv`).
Only use videos/transcripts you have the right to analyze.

## Step 1 - Register
`python scripts\register_videos.py` -> `work\video_registry.csv`. Open it and fill `title` / `creator_name` for local videos; enter `duration_seconds` if blank. Your edits are kept on re-runs.

## Step 2 - Get timestamped text (choose what you have)
- **Have transcripts (best):** `python scripts\import_transcripts.py`
- **Only video files, want text:** `pip install faster-whisper` then `python scripts\transcribe_local.py --model base.en --limit 1` (test one first), then without `--limit`. Machine transcripts are marked `asr_faster-whisper:<model>` and are hints only.
- **Neither:** skip transcripts; use Step 3 and/or manual marks.

## Step 3 - Optional loud-moment candidates
`pip install av numpy`, then `python scripts\audio_peaks.py --limit 3`. Windows around sudden loudness become candidates. Loud does not mean good.

## Step 4 - Build the annotation queue
`python scripts\build_queue.py --per-video 8 --control-fraction 0.25 --batch-size 40`
- Sources: manual marks > real creator chapters (Stage 3, for videos you registered) > transcript cue windows > audio-peak windows, plus **random low-signal controls** (about 25%) so Weak/Moderate examples exist.
- Outputs: `work\annotation_sheet_master.csv` (do not edit) and `work\batches\batch_001.csv ...`.
- Add `--blind-controls` to create control windows for videos that have no transcript/peaks (content unknown; still annotate them honestly).
- If you have more than you can label, `--max-total 600` samples round-robin across videos so many videos stay represented.

## Step 4b - Optional: AI-assisted pre-annotation
`python scripts\preannotate.py run --batch work\batches\batch_001.csv --limit 5` prepares frames, transcript context and a human-review report (and, only if you choose a provider, **unverified** AI suggestions). It never fills annotator/evidence/confidence, so nothing it writes can pass the validator until you review it. Full instructions: `docs\PREANNOTATION.md`. Review copies go in `work\review_copies\`; finalize with `scripts\finalize_reviewed.py`.

## Step 5 - Annotate
Copy a batch into `work\annotations\` with your name (`mkdir work\annotations` once, then `copy work\batches\batch_001.csv work\annotations\batch_001_alice.csv`), open it in Excel (UTF-8), and follow `docs\ANNOTATION_GUIDE.md`. For about 10% of batches (for example every tenth), have a **second person annotate the same batch** under their own `annotator_id` so agreement can be measured. Do not edit the prefilled columns.

## Step 6 - Validate
`python scripts\validate_annotations.py --sheets work\annotations\batch_001_alice.csv work\annotations\batch_001_bob.csv`
Outputs in `work\labeled_output\`: `segment_intelligence_labeled.csv/.jsonl`, `annotation_errors.csv` (fix and re-run), `annotation_report.md` (counts, agreement, rubric-circularity warning, Stage 4 readiness). Pass **all** your filled sheets each time; the output is rebuilt from scratch.

## Step 7 - Progress
`python scripts\progress_report.py` writes `PROGRESS_REPORT.md`. Repeat steps 4-7 until the thresholds are met.

## Step 8 - Train (Stage 4)
See `docs\STAGE4_TRAINING.md`.

## Planning numbers (estimates, not measurements)
- Reaching 400 graded segments from 40+ videos needs roughly 500-700 queue rows (some rows will be Unclassified or rejected) from 50-60 videos at ~8-12 rows each.
- Annotation takes roughly 2-3 minutes per row (watch 15-60 s, rate, write notes): about 17-35 hours for 400-700 rows. Plan the work in sessions of one batch (40 rows).
- Excellent clips may be rare. If Excellent stays below 15 examples, add more candidate moments from videos likely to contain them (manual marks, audio peaks), keep annotating controls honestly, and never relabel moments upward to hit a count.
