# Annotation cheat sheet - your batch (`annotation_sheet_master.csv`)

Based on your uploaded CSV, your `ANNOTATION_GUIDE.md`, and the workspace validator (`validate_annotations.py`). No label, score, or fact about the footage is filled in anywhere: I have not seen the video. Your CSV was not modified.

## 0. Before you start (3 minutes)
1. **Do not edit the master file.** Copy it: `mkdir work\annotations`, then `copy work\annotation_sheet_master.csv work\annotations\batch_001_yourname.csv`. Annotate the copy.
2. Open the copy in Excel. When saving choose **CSV UTF-8 (Comma delimited)**. Do not delete, reorder or rename columns; do not sort the file.
3. **Decimal point warning:** `label_confidence` must look like `0.7`. If your Windows region uses a decimal comma, Excel may write `0,7`, which the validator rejects.
4. Edit only the columns marked "YOU" below. Leave the prefilled columns alone.
5. Rows are in no particular order (they are shuffled on purpose). Do not annotate one by guessing from the transcript; watch each one.

## 1. What is in this batch
11 rows, all from **one video** (`source_video_id` = `local_6083e04c`, title `ymCHX_Dcc-U.en`), 31-33 seconds each, all with a transcript you provided (`user_provided`). Nothing is annotated yet.
- **8 rows `transcript_cue`:** windows picked because the caption text contains cue words. This is a sampling aid, **not** a sign the moment is good.
- **3 rows `control_low_signal`:** deliberately chosen windows with no cue words (rows 4, 5, 10). Annotate them exactly like the others; they are meant to give examples that are not obviously exciting. They are not automatically Weak.
- `video_file` and `source_video_url` are **empty**, so the sheet does not tell you where the video is. The title looks like a file name (`<id>.en`), and `ymCHX_Dcc-U` has the shape of an 11-character YouTube video ID. If that is the video you have the rights to review, open it yourself and seek to `start_hms`. **Check first:** at row 2's start time, the spoken words should match the `transcript_excerpt`. If the words do not line up (different cut or timing offset), stop and do not label from that video until you resolve it; use `Unclassified` and a note instead.
- Because this is one video, this batch is good for practice and for testing the validator, but the project needs 30+ source videos.

| Excel row | Segment (start -> end) | Source | Cue hits (aid only) |
|---|---|---|---|
| 2 | 0:03:18 -> 0:03:49 (198-229 s) | transcript_cue | 4 |
| 3 | 0:05:38 -> 0:06:11 (338-371 s) | transcript_cue | 6 |
| 4 | 0:24:06 -> 0:24:39 (1446-1479 s) | control_low_signal | 0 |
| 5 | 0:28:03 -> 0:28:35 (1683-1715 s) | control_low_signal | 0 |
| 6 | 0:19:16 -> 0:19:47 (1156-1187 s) | transcript_cue | 4 |
| 7 | 0:22:25 -> 0:22:56 (1345-1376 s) | transcript_cue | 6 |
| 8 | 0:18:05 -> 0:18:36 (1085-1116 s) | transcript_cue | 10 |
| 9 | 0:14:26 -> 0:14:58 (866-898 s) | transcript_cue | 9 |
| 10 | 0:12:56 -> 0:13:29 (776-809 s) | control_low_signal | 0 |
| 11 | 0:20:18 -> 0:20:50 (1218-1250 s) | transcript_cue | 6 |
| 12 | 0:05:01 -> 0:05:32 (301-332 s) | transcript_cue | 7 |

(The transcript excerpts contain invisible zero-width characters; ignore them.)

## 2. Every column (61) and what to enter
**Prefilled - do not edit (columns 1-17)**
| # | Column | Meaning |
|---|---|---|
| 1 | segment_id | Unique ID: video key + start second + end second. |
| 2 | source_video_id | Video key (here `local_6083e04c`). |
| 3 | source_video_title | Title from the registry (here a file name). |
| 4 | creator_name | Creator; blank here (registry not filled). |
| 5 | source_video_url | Link that jumps to the start; blank here. |
| 6 | video_file | Path to your local file; blank here. |
| 7-8 | start_seconds, end_seconds | Candidate window in seconds. |
| 9 | start_hms | Same start as H:MM:SS, for seeking in a player. |
| 10 | segment_duration_seconds | Length of the window. |
| 11 | candidate_source | Why it is in the queue (`transcript_cue`, `control_low_signal`, ...). |
| 12 | cue_hits_sampling_aid_only | Count of cue words. Not a score. |
| 13 | audio_peak_z_sampling_aid_only | Loudness aid (blank in this batch). |
| 14 | transcript_origin | Where the transcript came from (`user_provided`). |
| 15 | transcript_excerpt | Caption text of the window. Only a hint. |
| 16 | creator_chapter_title | Creator's chapter title if any (blank). |
| 17 | manual_note | Your note from manual marks (blank). |

**You fill these**
| # | Column | What to type | Needed? |
|---|---|---|---|
| 18 | annotator_id | Your name (never `test`, `sample`, `synth`, `fake`, `dummy`) | **Required on every row you touch** |
| 19 | annotation_date | Today, `YYYY-MM-DD` (format not checked, keep it consistent) | Recommended |
| 20 | evidence_type_used | How you judged it: `human_review` (you watched it), `frame_observation` (only looked at frames/screenshots), `transcript_observation` (read text only) | **Required for any graded label** |
| 21 | clip_quality_label | `Excellent`, `Strong`, `Moderate`, `Weak`, or `Unclassified` | **Required** |
| 22 | label_confidence | 0 to 1 (0.9 very sure, 0.7 fairly sure, 0.5 unsure; below 0.4 consider `Unclassified`) | **Required for graded labels** |
| 23-24 | adjust_start_seconds, adjust_end_seconds | Corrected boundaries in **plain seconds** (e.g. `205`, not `3:25`), only if the window is wrong | Optional |
| 25 | main_event | One short line: what the moment is (your words, after watching) | Optional |
| 26 | event_description | A few words on what happens, from what you saw | Optional |
| 27 | setup | What leads up to the event | Optional |
| 28 | payoff | The result/climax | Optional |
| 29 | event_category | One or more slugs separated by `\|` (list in section 3) | Optional |
| 30 | hook_type | One value from the hook list (section 3) | Optional |
| 31 | hook_strength | 0-10: how strongly the start grabs attention | **Required for graded labels** |
| 32 | time_to_hook_seconds | Seconds from the start until the hook lands | Optional |
| 33-50 | surprise, humor, chaos, action, suspense, emotional_reaction, visual_interest, audio_interest, unpredictability, replay_potential, shareability, story_clarity, standalone_context, retention_potential, payoff_strength, clip_completeness, ending_quality, event_intensity | 0-10 each (anchors in section 3). **Required for graded labels: hook_strength (31), standalone_context (45), payoff_strength (47), clip_completeness (48).** Leave others blank if you did not judge them. | see left |
| 51-60 | the ten Yes/No columns (section 3) | `true` or `false`; blank if not judged | Optional |
| 61 | notes | Anything useful: why you chose `Unclassified`, audio problems, offset in the captions, etc. | Optional |

Plain-language meaning of the ratings: **hook_strength** = does the start make you keep watching; **surprise** = unexpected turn; **humor** = funny; **chaos** = messy, destructive, out of control; **action** = amount of physical activity; **suspense** = tension; **emotional_reaction** = how strong the player/streamer/NPC reaction is; **visual_interest** = how interesting it looks; **audio_interest** = how interesting it sounds; **unpredictability** = hard to see coming; **replay_potential** = would you watch it again (your judgment); **shareability** = would you send it to someone; **story_clarity** = can you tell what is going on; **standalone_context** = understandable without the rest of the video; **retention_potential** = would a viewer stay to the end (your judgment, not data); **payoff_strength** = how satisfying the result is; **clip_completeness** = has a beginning, a result and a clean end; **ending_quality** = how well it ends; **event_intensity** = how big the main event is.

## 3. Exact allowed values
- **clip_quality_label:** `Excellent` | `Strong` | `Moderate` | `Weak` | `Unclassified` (the validator accepts any capitalization; use this spelling). **There is no `Reject` label.** Typing it makes the validator reject the row.
- **evidence_type_used:** `human_review` | `frame_observation` | `transcript_observation`. `transcript_observation` can **never** be `Excellent`.
- **Ratings (columns 31, 33-50):** numbers from **0 to 10**. Anchors: 0 absent, 2-3 slight, 5 clearly present but ordinary, 7-8 strong, 10 exceptional. Whole numbers are simplest. **Blank means "not assessed", not zero.**
- **label_confidence:** 0 to 1.
- **Yes/No columns:** the guide says true/false; write `true` or `false` (lowercase). The validator also accepts `yes/no/y/n/1/0` in any case. Leave blank if you did not judge it. The ten: understandable_without_full_video, strong_beginning, satisfying_payoff, suitable_for_vertical, requires_context, subtitles_would_help, has_dead_time, suitable_for_15_60s_short, has_natural_cut_point, ending_encourages_replay.
- **hook_type:** `immediate_action`, `curiosity`, `unexpected_event`, `npc_behavior`, `explosion`, `crash`, `police_chase`, `funny_dialogue`, `reaction`, `suspense`, `rare_discovery`, `unusual_physics`, `failure`, `challenge`, `other`.
- **event_category** (pipe-separated, e.g. `funny_moments|npc_reactions`): `funny_moments`, `npc_chaos`, `npc_reactions`, `police_chases`, `shootouts`, `car_crashes`, `vehicle_chaos`, `unexpected_events`, `glitches_and_bugs`, `rare_discoveries`, `easter_eggs`, `hidden_secrets`, `gameplay_fails`, `rage_moments`, `streamer_reactions`, `insane_moments`, `cinematic_moments`, `roleplay`, `exploration`, `story_moments`, `missions`, `rare_encounters`, `game_physics`, `destruction`, `experiments`, `challenges`, `comparison_content`, `other`.

## 4. Minimum for a valid row
- **Graded row (Excellent/Strong/Moderate/Weak):** annotator_id, evidence_type_used, clip_quality_label, label_confidence (0-1), and the four ratings hook_strength, standalone_context, payoff_strength, clip_completeness.
- **Unclassified row:** annotator_id and `Unclassified`; add a reason in `notes`. (Evidence type and confidence are not required.)
- A row with only notes/booleans and no label and no rating is treated as untouched and ignored.

## 5. Routine for each row (2-3 minutes)
1. Open the video at `start_hms`. Watch from a few seconds before to a few seconds after the window.
2. Confirm it is the right video and the timing matches. If not, `Unclassified` + note.
3. If the window cuts the moment off or includes a lot of unrelated time, enter corrected seconds in 23-24 (you can then judge the corrected clip).
4. Decide the **label first**, as a gut-level whole-clip judgment (section 6). Then rate the features. **Do not work the label out from your ratings.**
5. Fill evidence, confidence, the four required ratings (plus the rest if you can), your id and the date.
6. Do not copy the transcript, a chapter title or a cue word into `event_description`. Write what you saw.

## 6. Passing vs failing (shorthand; the guide defines only the five labels)
| Label | Plain meaning | Use as a clip? |
|---|---|---|
| **Excellent** | Strong hook, clear event, satisfying payoff, works as a Short without the rest of the video | **Pass** |
| **Strong** | Several clip qualities with one minor weakness | **Pass** |
| **Moderate** | Usable but weak hook, payoff or standalone clarity | **Borderline** |
| **Weak** | Little short-form potential: slow, confusing, needs context, dead time | **Fail** |
| **Unclassified** | You cannot judge it | Not used for training |

Questions to ask (answer them from the footage, not from the transcript): Does the start make me want to keep watching? Is it clear what is happening? Is there a satisfying result? Does it make sense without the rest of the video? Is there dead time? Does it end cleanly? The more strong "yes" answers, the higher the label.
**Optional sanity check, not a rule you apply mechanically** (these thresholds are from the earlier Stage 3 labeling guide and the Stage 4 rubric, not from your uploaded guide): Excellent usually goes with hook, payoff and standalone context all around 7 or higher; Weak usually goes with low clip_completeness (below 4) or heavy dead time; a moment that needs outside context to make sense is normally one level lower. If your label and ratings disagree wildly, re-watch and reconsider; do not simply change the label to match a formula.

## 7. Weak vs Reject (vs Unclassified vs skipping)
- **Weak = a real judgment:** you watched it, it is understandable, and it is a poor Short candidate. It is a **valid training example** (a genuine negative). Many `control_low_signal` rows should end up here or at Moderate.
- **Reject is not a label in your guide or the validator.** (It appeared as an option in the older Stage 2 template, which is superseded.) Do not type it.
- **Unclassified = you cannot judge it:** wrong video, video unavailable, timing does not match, can't hear/see enough, or the moment is cut so badly you cannot assess it. It is excluded from training. Put the reason in `notes`.
- **Do not use Weak for data problems** (wrong video, broken file): that would teach the model something false. Use `Unclassified`.
- **Leaving a row blank** = skip it. Fine if you truly cannot review it; **not** fine for rows you found boring or bad (skipping only the bad ones biases the dataset).
- If you want a separate "reject/discard" class later, that needs a change to the validator and trainer; it does not exist now.

## 8. Common mistakes
- Labeling from transcript keywords (explicitly not allowed) or from the cue-hit count.
- Marking `Excellent` with `transcript_observation`.
- Entering `0` when you did not judge something (leave it blank).
- Times like `3:25` in the adjust columns (use seconds), or an end time beyond the video length.
- `0,7` instead of `0.7`; unknown spellings like `Reject`, `crash` (use `car_crashes` or hook_type `crash`), `Police chase`.
- Editing prefilled columns or the master file; saving as plain CSV (not UTF-8) which garbles characters.
- Re-running `build_queue.py` after you started: it now only replaces untouched `batch_001.csv`-style files, but keep your filled sheets in `work\annotations\` anyway.

## 9. When you finish the batch
```
python scripts\validate_annotations.py --sheets work\annotations\batch_001_yourname.csv
```
Read `work\labeled_output\annotation_report.md` and fix anything listed in `annotation_errors.csv`, then run `python scripts\progress_report.py`. For about 10% of batches, have a second person annotate the same file under their own `annotator_id`; the validator reports their agreement.
