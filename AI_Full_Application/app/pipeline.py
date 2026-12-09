import os
import time
import uuid
import traceback
import zipfile
import json
import scipy.io.wavfile as wavfile
from typing import Dict, Any, List, Optional, Callable
from concurrent.futures import ThreadPoolExecutor

from app.ffmpeg_utils import get_video_metadata, extract_audio, extract_thumbnail
from app.audio_analyzer import AudioAnalyzer
from app.scene_analyzer import SceneAnalyzer
from app.transcription import Transcriber
from app.virality_engine import ViralityEngine
from app.metadata_generator import MetadataGenerator
from app.subtitles import SubtitleGenerator
from app.video_editor import VideoEditor
from app.gta6_engine_adapter import GTA6EngineAdapter

class ClippingPipeline:
    """Master pipeline orchestrating the entire AI viral clipping workflow."""

    def __init__(self, base_output_dir: str = "output"):
        self.base_output_dir = base_output_dir
        self.clips_dir = os.path.join(base_output_dir, "clips")
        self.subtitles_dir = os.path.join(base_output_dir, "subtitles")
        self.temp_dir = os.path.join(base_output_dir, "temp")
        os.makedirs(self.clips_dir, exist_ok=True)
        os.makedirs(self.subtitles_dir, exist_ok=True)
        os.makedirs(self.temp_dir, exist_ok=True)

        self.jobs_file = os.path.join(base_output_dir, "jobs.json")
        self.jobs: Dict[str, Dict[str, Any]] = {}
        self._job_secrets: Dict[str, str] = {}
        self._load_jobs()
        self.executor = ThreadPoolExecutor(max_workers=1)

    def _load_jobs(self):
        if os.path.exists(self.jobs_file):
            try:
                with open(self.jobs_file, "r", encoding="utf-8") as f:
                    self.jobs = json.load(f)
            except Exception:
                self.jobs = {}

    def _save_jobs(self):
        try:
            with open(self.jobs_file, "w", encoding="utf-8") as f:
                json.dump(self.jobs, f, indent=2)
        except Exception:
            pass

    def create_job(self, source_path_or_url: str, is_youtube: bool = False, settings: Optional[Dict[str, Any]] = None) -> str:
        job_id = str(uuid.uuid4())[:8]
        
        # Sanitize settings to prevent leaking API keys to disk or API responses
        safe_settings = dict(settings or {})
        raw_key = safe_settings.pop("gemini_api_key", None)
        if raw_key:
            self._job_secrets[job_id] = raw_key
            safe_settings["has_gemini_api_key"] = True

        self.jobs[job_id] = {
            "id": job_id,
            "source": source_path_or_url,
            "is_youtube": is_youtube,
            "status": "pending",
            "progress": 0.0,
            "stage": "Initialized",
            "message": "Job queued for processing...",
            "logs": ["Job created."],
            "settings": safe_settings,
            "clips": [],
            "metadata": {},
            "error": None,
            "created_at": time.time(),
            "updated_at": time.time()
        }
        self._save_jobs()
        return job_id

    def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        return self.jobs.get(job_id)

    def update_job(self, job_id: str, **kwargs):
        if job_id in self.jobs:
            self.jobs[job_id].update(kwargs)
            self.jobs[job_id]["updated_at"] = time.time()
            if "message" in kwargs and kwargs["message"]:
                self.jobs[job_id]["logs"].append(kwargs["message"])
            self._save_jobs()

    def run_job_async(self, job_id: str):
        self.executor.submit(self._execute_pipeline, job_id)

    def _execute_pipeline(self, job_id: str):
        job = self.jobs.get(job_id)
        if not job:
            return

        settings = job.get("settings", {})
        min_clips = int(settings.get("min_clips", 5))
        max_clips = int(settings.get("max_clips", 8))
        min_duration = float(settings.get("min_duration", 20.0))
        max_duration = float(settings.get("max_duration", 55.0))
        target_duration = float(settings.get("target_duration", 35.0))
        layout = settings.get("layout", "blurred_background")
        whisper_model = settings.get("whisper_model", "tiny")
        gemini_api_key = self._job_secrets.pop(job_id, None) or os.environ.get("GEMINI_API_KEY")

        try:
            video_file = job["source"]
            source_title = ""

            # Phase 0: If YouTube, download first
            if job["is_youtube"]:
                self.update_job(job_id, status="processing", progress=5.0, stage="Downloading YouTube Video", message="Fetching YouTube stream...")
                from app.youtube_downloader import YouTubeDownloader
                downloader = YouTubeDownloader(self.temp_dir)
                def _yt_cb(d):
                    pct = 5.0 + (d.get("percent", 0.0) * 0.15)
                    self.update_job(job_id, progress=round(pct, 1), message=f"Downloading: {d.get('percent', 0)}%")
                yt_res = downloader.download(job["source"], progress_callback=_yt_cb)
                video_file = yt_res["file_path"]
                source_title = yt_res.get("title", "") or ""

            # Phase 1: Video Probe & Metadata
            self.update_job(job_id, status="processing", progress=15.0, stage="Analyzing Video Structure", message="Probing video stream properties...")
            meta = get_video_metadata(video_file)
            job["metadata"] = meta
            duration_sec = meta["duration"]
            duration_min = duration_sec / 60.0
            self.update_job(job_id, message=f"Video identified: {meta['width']}x{meta['height']} @ {meta['fps']}fps, length: {duration_min:.1f} mins.")

            # Phase 2: Audio Extraction & Excitement Analysis
            self.update_job(job_id, progress=25.0, stage="Extracting & Analyzing Audio Dynamics", message="Scanning audio frequencies for screams, laughter, and high energy...")
            audio_wav = os.path.join(self.temp_dir, f"{job_id}_audio.wav")
            extract_audio(video_file, audio_wav)
            audio_analyzer = AudioAnalyzer()
            audio_results = audio_analyzer.analyze(audio_wav)
            spikes = audio_results.get("spikes", [])
            self.update_job(job_id, message=f"Audio analysis complete: detected {len(spikes)} excitement peaks and volume spikes.")

            # Phase 3: Facecam presence check
            self.update_job(job_id, progress=35.0, stage="Visual Dynamics & Streamer Detection", message="Checking streamer webcam location...")
            scene_analyzer = SceneAnalyzer()
            facecam = scene_analyzer.detect_facecam(video_file, duration_sec)
            fc_msg = f"Streamer webcam detected in {facecam.get('corner')} corner!" if facecam.get("detected") else "Full gameplay layout (no webcam detected)."
            self.update_job(job_id, message=fc_msg)

            # Phase 4: Identify Candidate Windows across Video
            self.update_job(job_id, progress=45.0, stage="Extracting Candidate Moments", message="Locating high-intensity candidate moments across the entire video...")
            virality_engine = ViralityEngine(
                min_clips=min_clips,
                max_clips=max_clips,
                min_duration=min_duration,
                max_duration=max_duration,
                target_duration=target_duration
            )
            candidate_windows = virality_engine.get_candidate_windows(audio_results, duration_sec)
            self.update_job(job_id, message=f"Selected {len(candidate_windows)} candidate event windows for deep analysis.")

            # Phase 5: Deep Multi-Modal Analysis for each Candidate Window
            self.update_job(job_id, progress=55.0, stage="Multi-Modal Deep Analysis", message=f"Transcribing dialogue and computing visual dynamics with Whisper ({whisper_model})...")
            transcriber = Transcriber(model_size=whisper_model)
            sr, full_wav_data = wavfile.read(audio_wav)
            gta6_adapter = GTA6EngineAdapter()

            analyzed_candidates = []
            for idx, cand in enumerate(candidate_windows):
                pct = 55.0 + (idx / len(candidate_windows) * 15.0)
                self.update_job(job_id, progress=round(pct, 1), message=f"Analyzing candidate moment {idx+1}/{len(candidate_windows)} at {cand['peak_time']:.1f}s...")

                s_time = cand["start"]
                e_time = cand["end"]
                dur = cand["duration"]

                # 1. Slice audio for this window and transcribe
                s_sample = max(0, int(s_time * sr))
                e_sample = min(len(full_wav_data), int(e_time * sr))
                slice_data = full_wav_data[s_sample:e_sample]
                slice_path = os.path.join(self.temp_dir, f"{job_id}_cand_{idx}.wav")
                wavfile.write(slice_path, sr, slice_data)

                # Transcribe with word timestamps
                try:
                    slice_transcripts = transcriber.transcribe(slice_path, word_timestamps=True)
                    # Shift transcript timestamps to absolute video time
                    for seg in slice_transcripts:
                        seg["start"] = round(seg["start"] + s_time, 2)
                        seg["end"] = round(seg["end"] + s_time, 2)
                        for w in seg.get("words", []):
                            w["start"] = round(w["start"] + s_time, 2)
                            w["end"] = round(w["end"] + s_time, 2)
                    dialogue_text = " ".join([seg["text"] for seg in slice_transcripts]).strip()
                except Exception:
                    slice_transcripts = []
                    dialogue_text = ""

                try:
                    if os.path.exists(slice_path):
                        os.remove(slice_path)
                except Exception:
                    pass

                # 2. NLP dialogue virality score
                nlp_res = transcriber.score_text_virality(dialogue_text)

                # 3. Visual motion and scene cut analysis for this window
                motion_res = scene_analyzer.analyze_window_motion(video_file, s_time, dur)

                cand["transcripts"] = slice_transcripts
                cand["transcript_text"] = dialogue_text
                cand["speech_score"] = nlp_res["score"]
                cand["keywords"] = nlp_res["keywords"]
                cand["motion_score"] = motion_res["motion_score"]
                cand["scene_cuts"] = motion_res["scene_cuts"]
                cand["is_static"] = motion_res["is_static"]

                # 4. GTA 6 Multimodal Gemini Vision Pre-annotation & 24-Weight Scoring
                if gta6_adapter.available:
                    self.update_job(
                        job_id,
                        message=f"Evaluating candidate {idx+1}/{len(candidate_windows)} with GTA 6 Gemini Vision..."
                    )
                    gta_res = gta6_adapter.evaluate_candidate(
                        video_path=video_file,
                        start_sec=s_time,
                        end_sec=e_time,
                        transcript_segments=slice_transcripts,
                        gemini_api_key=gemini_api_key,
                        job_id=job_id,
                        candidate_idx=idx + 1
                    )
                    cand["is_gemini_evaluated"] = gta_res.get("is_gemini_evaluated", False)
                    cand["evaluation_mode"] = gta_res.get("evaluation_mode", "heuristic_fallback")
                    cand["evaluation_error"] = gta_res.get("error")
                    cand["from_cache"] = gta_res.get("from_cache", False)
                    cand["video_fingerprint"] = gta_res.get("video_fingerprint", "")
                    cand["virality_score"] = gta_res.get("virality_score", 0.0)
                    cand["gta6_score"] = gta_res.get("score_0_to_10", 0.0)
                    cand["raw_score_0_to_10"] = gta_res.get("raw_score_0_to_10", 0.0)
                    cand["rating_completeness_pct"] = gta_res.get("rating_completeness_pct", 0.0)
                    cand["ai_label"] = gta_res.get("ai_label", "Unclassified")
                    cand["ai_rationale"] = gta_res.get("ai_rationale", "")
                    cand["main_event"] = gta_res.get("main_event", "")
                    cand["gta6_metrics"] = gta_res.get("metrics", {})
                    cand["uncertainties"] = gta_res.get("uncertainties", [])
                    if not cand["is_gemini_evaluated"] and cand.get("evaluation_error"):
                        self.update_job(
                            job_id,
                            message=f"Candidate {idx+1}: Gemini Vision fallback ({cand['evaluation_error']}). Using local heuristics."
                        )
                else:
                    cand["is_gemini_evaluated"] = False
                    cand["evaluation_mode"] = "heuristic_fallback"
                    cand["evaluation_error"] = gta6_adapter.import_error or "Workspace engine unavailable"
                    cand["from_cache"] = False
                    cand["ai_label"] = "Unclassified"
                    cand["ai_rationale"] = "GTA 6 Workspace engine unavailable. Scored with local heuristics."
                    cand["main_event"] = ""
                    cand["gta6_metrics"] = {}

                analyzed_candidates.append(cand)

            # Clean full wav file
            del full_wav_data

            # Phase 6: Virality Ranking and Adaptive Selection
            self.update_job(job_id, progress=72.0, stage="Ranking & Selecting Strongest Viral Clips", message="Evaluating hook potential, entertainment, intensity, and shareability...")
            ranked_clips = virality_engine.evaluate_and_rank_candidates(analyzed_candidates, duration_sec)
            selection_info = virality_engine.build_selection_summary(duration_sec, len(ranked_clips))
            job["clip_selection_info"] = selection_info
            if selection_info.get("fewer_than_requested"):
                self.update_job(job_id, message=selection_info["reason"])
            else:
                self.update_job(job_id, message=f"Selected {len(ranked_clips)} top viral moments for Shorts generation!")

            # Phase 7: Content-Aware Metadata & Title Synthesis
            self.update_job(job_id, progress=78.0, stage="Synthesizing Viral Titles & Hooks", message="Creating content-aware titles, hooks, and hashtags...")
            meta_gen = MetadataGenerator(gemini_api_key=gemini_api_key)
            for idx, clip in enumerate(ranked_clips):
                if source_title:
                    clip["source_title"] = source_title
                meta_item = meta_gen.generate_metadata_for_clip(clip, idx + 1)
                clip.update({
                    "title": meta_item["title"],
                    "hook": meta_item["hook"],
                    "description": meta_item["description"],
                    "hashtags": meta_item["hashtags"],
                    "reason": meta_item["reason"],
                    "content_type": meta_item.get("content_type", "uncertain"),
                    "metadata_source": meta_item.get("metadata_source", "heuristic_fallback"),
                    "metadata_error": meta_item.get("metadata_error")
                })

            # Phase 8: 9:16 Vertical Video Rendering with Burned-In Subtitles
            self.update_job(job_id, progress=82.0, stage="Rendering 9:16 Vertical Video & Subtitles", message="Formatting Shorts-style subtitles and rendering 1080x1920 vertical clips...")
            sub_style = settings.get("subtitle_style", "yellow")
            sub_size = int(settings.get("subtitle_font_size", 64))
            burn_subs = settings.get("burn_subtitles", True)
            subtitle_gen = SubtitleGenerator(color_scheme=sub_style, font_size=sub_size)
            video_editor = VideoEditor(output_dir=self.clips_dir)

            total_clips = len(ranked_clips)
            rendered_clips = []

            for i, clip in enumerate(ranked_clips):
                clip_idx = i + 1
                clip_id = f"{job_id}_{clip['id']}"
                clip_output_name = f"{clip_id}.mp4"
                sub_ass_path = os.path.join(self.subtitles_dir, f"{clip_id}.ass")
                sub_srt_path = os.path.join(self.subtitles_dir, f"{clip_id}.srt")
                sub_vtt_path = os.path.join(self.subtitles_dir, f"{clip_id}.vtt")

                # Generate ASS, SRT, and VTT subtitle formats
                subtitle_gen.generate_ass(
                    clip_transcripts=clip.get("transcripts", []),
                    clip_start=clip["start"],
                    output_ass_path=sub_ass_path
                )
                subtitle_gen.generate_srt(
                    clip_transcripts=clip.get("transcripts", []),
                    clip_start=clip["start"],
                    output_srt_path=sub_srt_path
                )
                subtitle_gen.generate_vtt(
                    clip_transcripts=clip.get("transcripts", []),
                    clip_start=clip["start"],
                    output_vtt_path=sub_vtt_path
                )

                # Render vertical video
                step_pct = 82.0 + (i / max(1, total_clips) * 16.0)
                self.update_job(
                    job_id,
                    progress=round(step_pct, 1),
                    message=f"Rendering clip {clip_idx}/{total_clips}: \"{clip['title']}\" ({clip['duration']}s)..."
                )

                rendered_file = video_editor.render_clip(
                    source_video=video_file,
                    start_sec=clip["start"],
                    end_sec=clip["end"],
                    output_filename=clip_output_name,
                    layout=layout,
                    subtitles_path=sub_ass_path if burn_subs else None,
                    facecam_info=facecam
                )

                thumb_filename = f"{clip_id}.jpg"
                thumb_path = os.path.join(self.clips_dir, thumb_filename)

                clip_data = {
                    "id": clip_id,
                    "index": clip_idx,
                    "rank": clip.get("rank", clip_idx),
                    "title": clip["title"],
                    "hook": clip["hook"],
                    "description": clip["description"],
                    "hashtags": clip["hashtags"],
                    "reason": clip.get("ai_rationale") or clip["reason"],
                    "virality_score": clip["virality_score"],
                    "is_gemini_evaluated": clip.get("is_gemini_evaluated", False),
                    "evaluation_mode": clip.get("evaluation_mode", "heuristic_fallback"),
                    "evaluation_error": clip.get("evaluation_error"),
                    "from_cache": clip.get("from_cache", False),
                    "metadata_source": clip.get("metadata_source", "heuristic_fallback"),
                    "metadata_error": clip.get("metadata_error"),
                    "content_type": clip.get("content_type", "uncertain"),
                    "ai_label": clip.get("ai_label", "Unclassified"),
                    "ai_rationale": clip.get("ai_rationale") or clip["reason"],
                    "main_event": clip.get("main_event", ""),
                    "score_0_to_10": clip.get("gta6_score", 0.0),
                    "raw_score_0_to_10": clip.get("raw_score_0_to_10", 0.0),
                    "rating_completeness_pct": clip.get("rating_completeness_pct", 0.0),
                    "gta6_metrics": clip.get("gta6_metrics", {}),
                    "metrics": clip["metrics"],
                    "start": clip["start"],
                    "end": clip["end"],
                    "duration": clip["duration"],
                    "video_url": f"/api/clips/{clip_id}/video",
                    "thumb_url": f"/api/clips/{clip_id}/thumb",
                    "vtt_url": f"/api/clips/{clip_id}/vtt",
                    "srt_url": f"/api/clips/{clip_id}/srt",
                    "ass_url": f"/api/clips/{clip_id}/ass",
                    "subtitles_file": sub_ass_path,
                    "srt_file": sub_srt_path,
                    "vtt_file": sub_vtt_path,
                    "file_path": rendered_file
                }
                rendered_clips.append(clip_data)

            # Phase 9: Finalize Job
            job["clips"] = rendered_clips
            self.update_job(
                job_id,
                status="completed",
                progress=100.0,
                stage="Completed",
                message=f"Successfully extracted and rendered {len(rendered_clips)} viral clip(s)!"
            )

            # Cleanup temporary wav
            try:
                if os.path.exists(audio_wav):
                    os.remove(audio_wav)
            except Exception:
                pass

        except Exception as e:
            traceback.print_exc()
            self.update_job(
                job_id,
                status="failed",
                stage="Error Encountered",
                message=f"Processing failed: {str(e)}",
                error=str(e)
            )

    def create_zip_package(self, job_id: str) -> Optional[str]:
        """Creates a downloadable ZIP bundle with all MP4 clips, subtitles, and metadata JSON."""
        job = self.jobs.get(job_id)
        if not job or not job.get("clips"):
            return None

        zip_path = os.path.join(self.temp_dir, f"{job_id}_viral_clips.zip")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            metadata_summary = []
            for clip in job["clips"]:
                file_path = clip.get("file_path")
                if file_path and os.path.exists(file_path):
                    zf.write(file_path, arcname=f"clips/{os.path.basename(file_path)}")
                
                thumb_path = os.path.join(self.clips_dir, f"{clip['id']}.jpg")
                if os.path.exists(thumb_path):
                    zf.write(thumb_path, arcname=f"thumbnails/{os.path.basename(thumb_path)}")

                sub_path = clip.get("subtitles_file")
                if sub_path and os.path.exists(sub_path):
                    zf.write(sub_path, arcname=f"subtitles/{os.path.basename(sub_path)}")

                metadata_summary.append({
                    "index": clip.get("index"),
                    "rank": clip.get("rank"),
                    "title": clip["title"],
                    "hook": clip["hook"],
                    "virality_score": clip["virality_score"],
                    "is_gemini_evaluated": clip.get("is_gemini_evaluated", False),
                    "evaluation_mode": clip.get("evaluation_mode", "heuristic_fallback"),
                    "ai_label": clip.get("ai_label", "Unclassified"),
                    "score_0_to_10": clip.get("score_0_to_10", 0.0),
                    "rating_completeness_pct": clip.get("rating_completeness_pct", 0.0),
                    "start": clip["start"],
                    "end": clip["end"],
                    "duration": clip["duration"],
                    "reason": clip["reason"],
                    "metrics": clip.get("metrics", {}),
                    "hashtags": clip["hashtags"],
                    "description": clip["description"]
                })

            zf.writestr("metadata.json", json.dumps(metadata_summary, indent=2))
        return zip_path
