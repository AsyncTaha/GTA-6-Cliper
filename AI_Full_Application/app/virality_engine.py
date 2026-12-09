import numpy as np
from typing import List, Dict, Any, Tuple, Optional

class ViralityEngine:
    """Combines multi-modal signals into ranked viral clips with contextual boundaries."""

    def __init__(
        self,
        min_clips: int = 5,
        max_clips: int = 10,
        min_duration: float = 20.0,
        max_duration: float = 55.0,
        target_duration: float = 35.0
    ):
        self.min_clips = min_clips
        self.max_clips = max_clips
        self.min_duration = min_duration
        self.max_duration = max_duration
        self.target_duration = target_duration

    def compute_max_feasible_clips(self, duration: float) -> int:
        """Calculates maximum feasible non-overlapping clips given video duration and clip constraints."""
        if duration <= 0:
            return 0
        min_spacing = max(self.min_duration, 25.0 if self.target_duration >= 25.0 else self.min_duration)
        if duration < min_spacing:
            return 1
        effective_stride = max(min_spacing, self.target_duration * 0.75)
        extra = 1 if (duration % effective_stride) >= self.min_duration else 0
        return max(1, int(duration // effective_stride) + extra)

    def build_selection_summary(self, duration: float, selected_count: int) -> Dict[str, Any]:
        """Summarizes requested vs feasible clip counts for transparent UI reporting."""
        max_feasible = self.compute_max_feasible_clips(duration)
        fewer = selected_count < self.min_clips
        reason = ""
        if fewer:
            reason = (
                f"Produced {selected_count} clip(s) instead of the requested minimum of {self.min_clips}: "
                f"a {duration:.1f}s video with {self.min_duration:.0f}s minimum clip length supports at most "
                f"{max_feasible} non-overlapping clip(s)."
            )
        return {
            "requested_min_clips": self.min_clips,
            "requested_max_clips": self.max_clips,
            "max_feasible_clips": max_feasible,
            "selected_clips": selected_count,
            "fewer_than_requested": fewer,
            "reason": reason,
        }

    def get_candidate_windows(self, audio_data: Dict[str, Any], duration: float) -> List[Dict[str, Any]]:
        """Identifies promising candidate time windows across the entire video based on audio spikes."""
        spikes = audio_data.get("spikes", [])
        candidates = []

        # Target 12 to 20 candidate moments across the timeline
        # First add top spikes
        used_times = []
        for sp in spikes:
            t = sp["timestamp"]
            if t < 5.0 or t > (duration - 10.0):
                continue
            if any(abs(t - u) < 40.0 for u in used_times):
                continue
            used_times.append(t)
            candidates.append({"peak_time": t, "audio_score": sp["score"], "type": sp["type"]})
            if len(candidates) >= 15:
                break

        # If we need more candidates to cover the entire stream, sample across video duration
        if len(candidates) < self.min_clips * 2 and duration > 60.0:
            grid_count = max(self.min_clips * 2, 8)
            step_dur = duration / (grid_count + 1)
            for i in range(1, grid_count + 1):
                t = i * step_dur
                if not any(abs(t - u) < 30.0 for u in used_times):
                    used_times.append(t)
                    candidates.append({"peak_time": round(t, 2), "audio_score": 50.0, "type": "checkpoint"})

        # Ensure even short videos (<= 60s) with no audio spikes yield at least one candidate window
        if not candidates and duration > 0:
            candidates.append({
                "peak_time": round(duration / 2.0, 2),
                "audio_score": 50.0,
                "type": "checkpoint",
            })

        # Build start/end windows for each candidate
        windows = []
        lead_time = 10.0
        tail_time = self.target_duration - lead_time

        for cand in candidates:
            p = cand["peak_time"]
            s = max(0.0, p - lead_time)
            e = min(duration, p + tail_time)
            if (e - s) < self.min_duration:
                e = min(duration, s + self.min_duration)
            if (e - s) < self.min_duration:
                s = max(0.0, e - self.min_duration)
            windows.append({
                "peak_time": p,
                "start": round(s, 2),
                "end": round(e, 2),
                "duration": round(e - s, 2),
                "audio_score": cand["audio_score"],
                "type": cand["type"]
            })

        return windows

    def evaluate_and_rank_candidates(
        self,
        candidates: List[Dict[str, Any]],
        duration: float
    ) -> List[Dict[str, Any]]:
        """Ranks candidates using composite multi-modal virality formula and applies NMS."""
        scored_clips = []

        for cand in candidates:
            # Check if candidate was evaluated by GTA 6 Gemini Vision Engine
            if cand.get("is_gemini_evaluated"):
                gm = cand.get("gta6_metrics", {})

                def _pct_or_none(keys):
                    for k in keys:
                        if k in gm and gm[k] is not None:
                            return round(float(gm[k]) * 10.0, 1)
                    return None

                hook_score = _pct_or_none(["hook_strength"])
                unexpected_score = _pct_or_none(["surprise", "unpredictability"])
                entertainment_score = _pct_or_none(["humor", "emotional_reaction"])
                gameplay_intensity = _pct_or_none(["action", "event_intensity"])
                retention_score = _pct_or_none(["retention_potential", "replay_potential"])

                composite_score = round(float(cand.get("virality_score", 0.0)), 1)
                is_gemini = True
                eval_mode = "gemini_multimodal_vision"
                ai_label = cand.get("ai_label", "Unclassified")
                ai_rationale = cand.get("ai_rationale", "")
                main_event = cand.get("main_event", "")
                gta6_score = float(cand.get("gta6_score", 0.0))
                raw_score_0_to_10 = float(cand.get("raw_score_0_to_10", 0.0))
                completeness = float(cand.get("rating_completeness_pct", 0.0))
                eval_error = None
            else:
                audio_score = cand.get("audio_score", 50.0)
                motion_score = cand.get("motion_score", 50.0)
                nlp_score = cand.get("speech_score", 40.0)
                keywords = cand.get("keywords", [])

                # 1. Hook potential (first 3-5 seconds): combination of motion + audio jump
                hook_score = round(min(99.0, max(55.0, (motion_score * 0.45 + audio_score * 0.45 + 15.0))), 1)

                # 2. Unexpectedness: audio spike ratio + keyword bonus
                unexpected_score = round(min(99.0, max(52.0, (audio_score * 0.55 + len(keywords) * 8.0 + 20.0))), 1)

                # 3. Entertainment Value: streamer reaction + dialogue score
                entertainment_score = round(min(99.0, max(50.0, (audio_score * 0.40 + nlp_score * 0.45 + 20.0))), 1)

                # 4. Gameplay Intensity: sustained visual motion + combat/chase audio
                gameplay_intensity = round(min(99.0, max(50.0, (motion_score * 0.55 + audio_score * 0.35 + 15.0))), 1)

                # 5. Rewatch & Retention Potential
                retention_score = round(min(99.0, max(50.0, (hook_score * 0.35 + unexpected_score * 0.35 + entertainment_score * 0.30))), 1)

                # Composite 0-100 Virality Score
                composite_score = round(
                    hook_score * 0.25 +
                    unexpected_score * 0.25 +
                    entertainment_score * 0.25 +
                    gameplay_intensity * 0.15 +
                    retention_score * 0.10,
                    1
                )
                composite_score = max(60.0, min(98.5, composite_score))
                is_gemini = False
                eval_mode = cand.get("evaluation_mode", "heuristic_fallback")
                ai_label = "Unclassified"
                ai_rationale = cand.get("ai_rationale") or "Scored via local audio dynamics and motion heuristics (Gemini evaluation was not performed or failed)."
                main_event = ""
                gta6_score = 0.0
                raw_score_0_to_10 = 0.0
                completeness = 0.0
                eval_error = cand.get("evaluation_error")

            scored_clips.append({
                "start": cand["start"],
                "end": cand["end"],
                "duration": cand["duration"],
                "peak_time": cand["peak_time"],
                "virality_score": composite_score,
                "is_gemini_evaluated": is_gemini,
                "evaluation_mode": eval_mode,
                "evaluation_error": eval_error,
                "from_cache": bool(cand.get("from_cache", False)),
                "video_fingerprint": cand.get("video_fingerprint", ""),
                "uncertainties": cand.get("uncertainties", []),
                "ai_label": ai_label,
                "ai_rationale": ai_rationale,
                "main_event": main_event,
                "gta6_score": gta6_score,
                "raw_score_0_to_10": raw_score_0_to_10,
                "rating_completeness_pct": completeness,
                "gta6_metrics": cand.get("gta6_metrics", {}),
                "metrics": {
                    "hook_potential": hook_score,
                    "unexpectedness": unexpected_score,
                    "entertainment": entertainment_score,
                    "gameplay_intensity": gameplay_intensity,
                    "retention_potential": retention_score,
                },
                "detected_keywords": cand.get("keywords", []),
                "transcript_text": cand.get("transcript_text", ""),
                "transcripts": cand.get("transcripts", [])
            })

        # Sort by genuine Gemini 24-factor score first (when available), then virality_score descending
        scored_clips.sort(
            key=lambda x: (x.get("is_gemini_evaluated", False), x.get("gta6_score", 0.0), x["virality_score"]),
            reverse=True,
        )

        # Non-Maximum Suppression (NMS)
        final_clips = []
        for clip in scored_clips:
            overlap = False
            for chosen in final_clips:
                inter_start = max(clip["start"], chosen["start"])
                inter_end = min(clip["end"], chosen["end"])
                if inter_end > inter_start:
                    inter_dur = inter_end - inter_start
                    union_dur = (clip["duration"] + chosen["duration"]) - inter_dur
                    iou = inter_dur / max(union_dur, 1.0)
                    if iou > 0.20 or abs(clip["peak_time"] - chosen["peak_time"]) < 25.0:
                        overlap = True
                        break
            if not overlap:
                final_clips.append(clip)
                if len(final_clips) >= self.max_clips:
                    break

        # ADAPTIVE MINIMUM CLIP COUNT: never force duplicates or heavy overlaps on short videos
        max_feasible = self.compute_max_feasible_clips(duration)
        effective_min_clips = min(self.min_clips, max_feasible)
        if len(final_clips) < effective_min_clips:
            for clip in scored_clips:
                if clip in final_clips:
                    continue
                too_close = False
                for chosen in final_clips:
                    inter_start = max(clip["start"], chosen["start"])
                    inter_end = min(clip["end"], chosen["end"])
                    inter_dur = max(0.0, inter_end - inter_start)
                    union_dur = (clip["duration"] + chosen["duration"]) - inter_dur
                    iou = inter_dur / max(union_dur, 1.0)
                    if iou > 0.25 or abs(clip["peak_time"] - chosen["peak_time"]) < max(self.min_duration, 20.0):
                        too_close = True
                        break
                if not too_close:
                    final_clips.append(clip)
                    if len(final_clips) >= effective_min_clips:
                        break

        # Preserve ranking metadata (1 = highest scoring) before chronological sort
        final_clips.sort(
            key=lambda x: (x.get("is_gemini_evaluated", False), x.get("gta6_score", 0.0), x["virality_score"]),
            reverse=True,
        )
        for rank_idx, c in enumerate(final_clips, 1):
            c["rank"] = rank_idx

        # Sort chronologically for intuitive playback
        final_clips.sort(key=lambda x: x["start"])

        for i, c in enumerate(final_clips):
            c["id"] = f"clip_{i+1:02d}"
            c["index"] = i + 1

        return final_clips
