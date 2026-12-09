# Annotation guide (use this; it replaces the older 1-5 template)

You are producing **honest human judgments about individual moments**. They are estimates of clip quality, not viewer metrics. Do not infer anything from a video's title, popularity, or the candidate source (cue words/loudness).
Note: the Stage 2 file `segment_training_template.csv` used 1-5 scales and different column names; it is **superseded**. Annotate a copy of a file from `work\batches\` saved in `work\annotations\` (0-10 scales, matching the Stage 3 labeling guide and Stage 4 trainer).

## Per-row procedure (about 2-3 minutes)
1. Open the moment: if `source_video_url` is filled, open it (it jumps to the start). For a local file, open `video_file` and seek to `start_hms` (VLC: `vlc --start-time=<start_seconds> "<video_file>"`).
2. Watch from a few seconds before the start to a few seconds after the end. `transcript_excerpt` is only a hint (it may be machine-generated and wrong).
3. If the boundaries are wrong, enter corrected seconds in `adjust_start_seconds` / `adjust_end_seconds`. A good Short starts at the hook and ends just after the payoff.
4. Fill `evidence_type_used`: `human_review` (you watched it), `frame_observation` (you only examined frames/screenshots), `transcript_observation` (text only, did not watch).
5. Choose `clip_quality_label` **first, as a holistic judgment**: Excellent / Strong / Moderate / Weak / Unclassified. Then rate the features. Do **not** compute the label from your own ratings; if labels reproduce the rubric almost exactly, the validator warns and a trained model would learn only that formula.
6. Set `label_confidence` (0-1): 0.9 very sure, 0.7 fairly sure, 0.5 unsure, below 0.4 consider Unclassified.
7. Fill `annotator_id` (your name; never `test`, `sample`, `synth`, `fake`, `dummy`) and `annotation_date`. Leave a row completely blank to skip it.

## Labels
- **Excellent:** strong hook, clear event, satisfying payoff, works as a Short without the rest of the video.
- **Strong:** several clip qualities, one minor weakness.
- **Moderate:** usable but a weak hook, payoff, or standalone clarity.
- **Weak:** little short-form potential (slow, confusing, needs context, dead time).
- **Unclassified:** you cannot tell. `transcript_observation` evidence cannot be Excellent.

## Ratings 0-10
0 absent - 2/3 slight - 5 clearly present but ordinary - 7/8 strong - 10 exceptional. Fields: hook_strength, surprise, humor, chaos, action, suspense, emotional_reaction, visual_interest, audio_interest, unpredictability, replay_potential, shareability, story_clarity, standalone_context, retention_potential, payoff_strength, clip_completeness, ending_quality, event_intensity.
**Required for any graded label:** hook_strength, payoff_strength, standalone_context, clip_completeness. Blank = not assessed (never zero). `retention_potential` / `replay_potential` are your judgment of likely behavior, not data.

## Other fields
- `hook_type`: immediate_action, curiosity, unexpected_event, npc_behavior, explosion, crash, police_chase, funny_dialogue, reaction, suspense, rare_discovery, unusual_physics, failure, challenge, other; `time_to_hook_seconds`: seconds until the hook lands.
- `event_category` (pipe-separated): funny_moments, npc_chaos, npc_reactions, police_chases, shootouts, car_crashes, vehicle_chaos, unexpected_events, glitches_and_bugs, rare_discoveries, easter_eggs, hidden_secrets, gameplay_fails, rage_moments, streamer_reactions, insane_moments, cinematic_moments, roleplay, exploration, story_moments, missions, rare_encounters, game_physics, destruction, experiments, challenges, comparison_content, other.
- `main_event`, `event_description`, `setup`, `payoff`: short factual notes in your own words about what you saw.
- True/false: understandable_without_full_video, strong_beginning, satisfying_payoff, suitable_for_vertical, requires_context, subtitles_would_help, has_dead_time, suitable_for_15_60s_short, has_natural_cut_point, ending_encourages_replay.

## Consistency rules
- Annotate **every** row, including low-signal controls and rows that look boring. Many controls should come out Weak/Moderate; skipping the weak ones would bias the dataset.
- Calibrate first: both annotators label the same first 20 rows, compare, discuss differences, then continue independently.
- Do not upgrade labels to reach a class count. Do not use the video's views or the candidate source as evidence.
- Do not copy the chapter title, manual note, or transcript into `event_description` without checking the footage.
- Second annotator on about 10% of batches; the validator reports exact agreement and weighted kappa.
