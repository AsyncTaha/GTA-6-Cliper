# AI-assisted pre-annotation (optional)

**What it is:** a batch tool that prepares each candidate for you (video frames, transcript context, a review report) and, if you choose, asks an AI to **suggest** some values. **What it is not:** a labeler. Suggestions are unverified hints that you must check by watching the clip. Nothing it writes can reach training until you review it.

## 0. Honest status
- Built and tested here with **synthetic fixtures and scripted stand-in model servers only**. It has **not** been run on real GTA 6 footage and **no real vision model** has been run by me. Windows 11 itself is untested (pure Python, `pathlib`, standard library; frame extraction needs one of the options below).
- The default provider is **`none`**: no AI is called, no judgment is made; you still get frames + transcript context + report, which already saves time (you can see the moment without seeking).
- Stills and text cannot show **motion or audio**. AI suggestions from them are weak for hook strength, payoff, pacing and replay value. Treat them as triage, not truth.

## 1. What the pipeline does
1. Reads your candidate sheet (any file from `build_queue.py`; all 61 original columns are preserved).
2. Finds the matching **video** and **transcript** (registry, `--video` / `--transcript` options, or `work\transcripts`).
3. Extracts the transcript **context** around the window (before / inside / after) and a few **frames** (default 4, 448 px wide, one frame in memory at a time).
4. Optionally asks an AI provider for structured suggestions (basis `transcript`, `visual` or `both`, a confidence, and a short evidence note for every field).
5. Applies **code-enforced guardrails** (section 6) and pre-fills **blank cells only**.
6. Writes a **separate** pre-annotated CSV, a details file with every suggestion (kept or withheld, with reasons), and a **human-review report** (HTML + CSV).
Rows a human already touched are skipped and copied unchanged. The input sheet is never modified. Processing is **batch-wise and resumable** (`--limit`, `--offset`, `--segments`).

## 2. Install (Windows CMD). Pick only what you need
```
cd /d C:\path\to\GTA6_Local_Annotation_Workspace
python --version
```
(Python 3.11 is fine.)

| Goal | Command | Notes |
|---|---|---|
| **No AI, no frames** | nothing | transcript context + report only |
| **Frames (recommended)** | `pip install av pillow` | light wheels; no FFmpeg install needed |
| Frames alternative | put `ffmpeg.exe` on PATH, or `pip install opencv-python` | the tool tries av+pillow, then ffmpeg, then OpenCV |
| **Local AI (free)** | install Ollama from ollama.com, then `ollama pull <vision-model>` | the model must support images and fit in 8 GB RAM; CPU-only is slow. Examples people use are small vision models such as moondream, llava-phi3 or gemma3:4b; I have not tested any, and availability/quality change, so check `ollama list` and start with `--limit 1` |
| Local AI alternative | LM Studio or a llama.cpp server with a vision model, then `--provider openai_compat` | local OpenAI-compatible endpoint |
| Hosted free tiers | any service with an OpenAI-compatible endpoint (see its docs for the base URL) | **your frames and transcript text are sent to that service**; check its terms and that you have the rights; rate limits apply |
| **No API at all, any assistant** | `--provider pack` | exports prompt + frames per candidate; you paste them into a chat assistant you use and import its JSON (section 4C) |

API keys are never stored: if a service needs one, set it for the current window only (`set MY_KEY=...`) and pass its **name**: `--api-key-env MY_KEY`.

## 3. Run your first batch
Register first if you have not (`python scripts\register_videos.py`). If your batch rows have no `video_file` (like your first sheet), pass the files explicitly.

**A. No AI (safe default; prepares everything for manual review)**
```
python scripts\preannotate.py run --batch work\annotation_sheet_master.csv --key local_6083e04c --video "C:\path\to\video.mp4" --transcript "C:\path\to\video.srt" --limit 5
```
(Use `work\batches\batch_001.csv` instead of the master once you have batches. `--key` is the `source_video_id` in the sheet.)

**B. Local model through Ollama**
```
python scripts\preannotate.py run --batch work\batches\batch_001.csv --key local_6083e04c --video "C:\path\to\video.mp4" --transcript "C:\path\to\video.srt" --provider ollama --model YOUR_VISION_MODEL --limit 3 --validate-check
```
For LM Studio / llama.cpp: `--provider openai_compat --base-url http://127.0.0.1:1234/v1 --model YOUR_MODEL`.

**C. Any assistant (no API): pack, then import**
```
python scripts\preannotate.py run --batch work\batches\batch_001.csv --provider pack --limit 5
```
For each folder in `work\ai_packs\batch_001\<segment_id>\` give the assistant `prompt.txt` and the JPEGs and ask it to return the JSON. Save one line per candidate in a file (`answers.jsonl`): `{"segment_id": "...", "response": <the JSON or text>, "model": "name"}`, then:
```
python scripts\preannotate.py import-suggestions --batch work\batches\batch_001.csv --responses answers.jsonl
```
Imported answers go through the same guardrails. A segment must have been packed first (so the evidence is on record).

Useful options: `--frames 3`, `--no-frames`, `--frame-backend av|ffmpeg|opencv`, `--redo`, `--segments id1,id2`, `--offset N`, `--policy FILE`, `--validate-check`.
Outputs: `work\preannotated\<batch>_preannotated.csv`, `..._ai_details.jsonl`, `work\review\<batch>_review_report.html`, `..._review_queue.csv`, `work\frames\<segment_id>\*.jpg`. Re-running with the same batch resumes; rows that failed are retried; if you edited the pre-annotated CSV by hand it is **not** overwritten (a timestamped file is written instead).

## 4. Review the AI suggestions
1. Open `work\review\<batch>_review_report.html` in a browser. Each card shows times, frames, transcript context, the AI suggestions with **basis** (transcript / visual / both) and **confidence**, what was withheld and why, timing/identity flags, and **what needs human verification**. `..._review_queue.csv` lists rows with problems first.
2. Make a **copy** of the pre-annotated CSV for yourself, outside `work\annotations`: `mkdir work\review_copies` then `copy work\preannotated\batch_001_preannotated.csv work\review_copies\batch_001_review.csv`. (Keeping it out of `work\annotations` stops unreviewed AI values from inflating the progress report.)
3. For every row: **watch the clip**, then fix or clear anything you disagree with, fill `annotator_id`, `evidence_type_used` and `label_confidence` yourself, and set `human_review_status` to `verified` (all AI values kept as they are), `edited`, or `rejected_ai`. Resolve timing flags first (wrong video / offset captions -> `Unclassified` + note).
4. Do not mark rows verified without watching them. The finalize step warns if 90% or more of your verified rows are identical to the AI's.

## 5. Finalize, validate, train
```
python scripts\finalize_reviewed.py --reviewed work\review_copies\batch_001_review.csv --validate
python scripts\validate_annotations.py --sheets work\annotations\batch_001_final.csv
python scripts\progress_report.py
```
- Finalize exports only rows you reviewed (plus rows you annotated from scratch), clears AI values you rejected, refuses AI-looking `annotator_id`s and missing evidence/confidence, and writes `..._final.csv` (exact annotation columns + `ai_assist_status`) and `..._final_provenance.csv` (AI suggestion vs your final label per row).
- **Unreviewed AI-prefilled rows cannot pass the existing validator** (no `annotator_id`), so AI labels cannot leak into training by accident.
- Then continue with `docs\STAGE4_TRAINING.md`. Keep the provenance file: you can later compare AI-assisted and manual labels or exclude AI-assisted rows from a training run.

## 6. Guardrails (enforced in code; configurable in `config\preannotate_policy.json`)
| Rule | Default |
|---|---|
| AI never fills `annotator_id`, `annotation_date`, `evidence_type_used`, `label_confidence`, adjust times, `notes`, `time_to_hook_seconds`, `audio_interest`, `has_dead_time` | on |
| Only **blank** cells are filled; rows a human touched are skipped | on |
| Field accepted only if confidence >= 0.5 and basis is valid (visual claims need frames, transcript claims need a transcript) | on |
| Transcript-only evidence: only humor, emotional_reaction, story_clarity, subtitles_would_help; confidence capped at 0.5 | on |
| **A quality label needs frames (>= 3) AND a transcript, label confidence >= 0.6, and all four required ratings supported; transcript cue words never create a label** | on |
| AI labels capped at `Strong` (never Excellent; Excellent needs a human watching) | on |
| Speculative fields (replay, retention, shareability) shown in the report only, not pre-filled | on (`prefill_speculative_fields`) |
| Text fields (main_event, event_description, setup, payoff) shown in the report only | on (`prefill_text_fields`) |
| Invalid values (rating outside 0-10, unknown hook/category/enums) are withheld | on |
| Provider errors/malformed output leave the row blank and are reported | on |
Loosening a rule is your decision; it does not change the annotation schema or the validator.

## 7. Files added
`scripts\preannotate.py`, `preann_lib.py`, `review_report.py`, `finalize_reviewed.py`, `extract_candidate_frames.py`; `config\ai_providers.json`, `config\preannotate_policy.json`; `tests\` (suite + fixtures); `examples\synthetic_example\` (synthetic outputs); this document. **No existing script was modified** (a test compares checksums).

## 8. Tests actually performed
`python -m unittest discover -s tests -v` -> **46 tests, all passed** (run with ResourceWarnings as errors; Linux, Python 3.12 with a Python 3.11 syntax check). They cover: CSV/column/cell preservation and BOM/Unicode; input never modified; completed and partially annotated rows never overwritten; notes preserved; human-owned columns never filled; hand-edited output not overwritten; provider `none` makes no judgments; frames from three backends (PyAV+Pillow, ffmpeg, OpenCV) at the requested width; missing video, missing transcript, corrupt transcript, not-an-annotation-sheet; the AI-label cap, confidence thresholds, transcript-only rules, false visual claims, out-of-range/invalid values, malformed output, HTTP 500, connection refused; the Ollama and OpenAI-compatible request shapes; API key read only from the environment and never written; pack-and-import flow; unreviewed AI rows rejected by the existing validator; full review -> finalize -> validator flow; finalize rules and the automation-bias warning; report escaping of hostile text; batching with resume (24 candidates in batches of 6; peak child memory about 85 MB with frames); and a regression run of the existing register -> import -> queue -> validate -> progress workflow plus checksums of the existing scripts. **All of this used synthetic video/subtitles and scripted stand-in servers; it proves the plumbing and guardrails, not any AI's judgment quality, and says nothing about real GTA 6 footage.**

## 9. Limitations
- No real vision model was run; quality of suggestions with small local models on 8 GB RAM is unknown and probably modest. Expect many fields to be withheld and many labels to be left blank, by design.
- Four stills + text cannot capture pacing, motion or audio; there is no audio analysis here.
- Machine/auto captions can be wrong; caption timing may not match your video file (the report flags obvious cases only).
- Anchoring/automation bias is real: seeing AI values can pull your judgment. The provenance file and the unchanged-rate warning exist for this reason; consider labeling some rows blind.
- With hosted providers, frames and transcript text leave your computer.
- Pre-annotation does not replace the 200 / 30 / 3 / 15 targets; only reviewed human labels count.
- Windows 11 not tested; if something fails, send the console output.
