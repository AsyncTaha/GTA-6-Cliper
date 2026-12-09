import os
import shutil
from typing import Optional, List
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, BackgroundTasks
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.pipeline import ClippingPipeline

app = FastAPI(title="AI Viral GTA 6 Stream Clipper", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

pipeline = ClippingPipeline(base_output_dir="output")

class AnalyzeRequest(BaseModel):
    source_type: str  # "local" or "youtube"
    file_path: Optional[str] = None
    youtube_url: Optional[str] = None
    min_clips: int = 5
    max_clips: int = 8
    min_duration: float = 20.0
    max_duration: float = 55.0
    target_duration: float = 35.0
    layout: str = "blurred_background"
    whisper_model: str = "tiny"
    gemini_api_key: Optional[str] = None
    burn_subtitles: bool = True
    subtitle_style: str = "yellow"
    subtitle_font_size: int = 64

class RetrimRequest(BaseModel):
    start: float
    end: float
    layout: Optional[str] = None

@app.get("/api/system_info")
def get_system_info():
    """Returns workspace info and available models."""
    return {
        "local_videos": [],
        "default_video": None,
        "whisper_models": ["tiny", "base"],
        "layouts": [
            {"id": "blurred_background", "name": "Blurred Background (Gaming Standard)", "desc": "Sharp 16:9 gameplay centered over 9:16 blurred dynamic gameplay background."},
            {"id": "smart_center_crop", "name": "Smart 9:16 Center Crop", "desc": "Full screen vertical crop tracking center action."},
            {"id": "split_screen", "name": "Split Screen (Facecam + Gameplay)", "desc": "Top reaction facecam with centered gameplay below."}
        ]
    }

@app.post("/api/analyze")
def start_analysis(req: AnalyzeRequest):
    """Initiates an asynchronous analysis and clipping job."""
    if req.source_type == "youtube":
        if not req.youtube_url:
            raise HTTPException(status_code=400, detail="YouTube URL required")
        source = req.youtube_url
        is_yt = True
    else:
        if not req.file_path:
            raise HTTPException(status_code=400, detail="Local video file path required")
        source = req.file_path
        if not os.path.exists(source):
            # Check relative to cwd
            if os.path.exists(os.path.join(".", source)):
                source = os.path.abspath(os.path.join(".", source))
            else:
                raise HTTPException(status_code=404, detail=f"File not found: {source}")
        is_yt = False

    settings = {
        "min_clips": req.min_clips,
        "max_clips": req.max_clips,
        "min_duration": req.min_duration,
        "max_duration": req.max_duration,
        "target_duration": req.target_duration,
        "layout": req.layout,
        "whisper_model": req.whisper_model,
        "gemini_api_key": req.gemini_api_key,
        "burn_subtitles": req.burn_subtitles,
        "subtitle_style": req.subtitle_style,
        "subtitle_font_size": req.subtitle_font_size
    }

    job_id = pipeline.create_job(source, is_youtube=is_yt, settings=settings)
    pipeline.run_job_async(job_id)

    return {"job_id": job_id, "status": "started"}

def _enrich_job_for_display(job: dict) -> dict:
    """Return a non-mutating copy of job with backward-compatible derived display_rank for legacy clips."""
    out = dict(job)
    orig_clips = job.get("clips") or []
    clips = [dict(c) for c in orig_clips]
    out["clips"] = clips

    if not clips:
        return out

    # Derive display_rank from existing scores ONLY when all clips have valid numeric scores
    needs_rank = any(c.get("rank") is None for c in clips)
    if needs_rank:
        scored_indices = []
        all_have_scores = True
        for idx, c in enumerate(clips):
            if c.get("is_gemini_evaluated") and c.get("score_0_to_10") is not None:
                try:
                    sc = float(c["score_0_to_10"])
                    scored_indices.append((sc, float(c.get("virality_score") or 0.0), -idx, idx))
                    continue
                except (TypeError, ValueError):
                    pass
            if c.get("virality_score") is not None:
                try:
                    sc = float(c["virality_score"])
                    scored_indices.append((sc, sc, -idx, idx))
                    continue
                except (TypeError, ValueError):
                    pass
            all_have_scores = False
            break

        if all_have_scores and scored_indices:
            scored_indices.sort(reverse=True)
            rank_map = {item[3]: r for r, item in enumerate(scored_indices, 1)}
            for idx, c in enumerate(clips):
                if c.get("rank") is None:
                    c["display_rank"] = rank_map[idx]
                    c["rank_derived"] = True
                else:
                    c["display_rank"] = c["rank"]
                    c["rank_derived"] = False
        else:
            for c in clips:
                c["display_rank"] = c.get("rank")
                c["rank_derived"] = False
    else:
        for c in clips:
            c["display_rank"] = c.get("rank")
            c["rank_derived"] = False

    return out


@app.get("/api/jobs/recent")
def get_recent_job():
    """Returns the most recent completed job with existing generated clips if available."""
    completed_jobs = [
        j for j in pipeline.jobs.values()
        if j.get("clips") and any(os.path.exists(c.get("file_path", "")) for c in j["clips"])
    ]
    if completed_jobs:
        completed_jobs.sort(key=lambda x: x.get("updated_at", 0), reverse=True)
        return _enrich_job_for_display(completed_jobs[0])
    return None

@app.get("/api/jobs/{job_id}")
def get_job_status(job_id: str):
    """Retrieves status, progress, logs, and generated clips for a job."""
    job = pipeline.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return _enrich_job_for_display(job)

@app.post("/api/upload")
async def upload_video(file: UploadFile = File(...)):
    """Uploads a video file to output/temp/ directory."""
    temp_dir = "output/temp"
    os.makedirs(temp_dir, exist_ok=True)
    file_path = os.path.join(temp_dir, file.filename)
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
    return {
        "filename": file.filename,
        "file_path": os.path.abspath(file_path),
        "size_mb": round(os.path.getsize(file_path) / (1024 * 1024), 1)
    }

@app.get("/api/clips/{clip_id}/video")
def stream_clip_video(clip_id: str):
    """Streams the rendered vertical MP4 video file with Range support."""
    clip_file = os.path.join("output/clips", f"{clip_id}.mp4")
    if not os.path.exists(clip_file):
        raise HTTPException(status_code=404, detail="Clip video not found")
    return FileResponse(clip_file, media_type="video/mp4")

@app.get("/api/clips/{clip_id}/thumb")
def get_clip_thumbnail(clip_id: str):
    """Returns thumbnail JPEG for clip."""
    thumb_file = os.path.join("output/clips", f"{clip_id}.jpg")
    if not os.path.exists(thumb_file):
        raise HTTPException(status_code=404, detail="Thumbnail not found")
    return FileResponse(thumb_file, media_type="image/jpeg")

@app.get("/api/clips/{clip_id}/vtt")
def get_clip_vtt(clip_id: str):
    """Returns WebVTT subtitles for HTML5 video player."""
    vtt_file = os.path.join("output/subtitles", f"{clip_id}.vtt")
    if not os.path.exists(vtt_file):
        raise HTTPException(status_code=404, detail="VTT subtitles not found")
    return FileResponse(vtt_file, media_type="text/vtt")

@app.get("/api/clips/{clip_id}/srt")
def get_clip_srt(clip_id: str):
    """Downloads SRT subtitle file."""
    srt_file = os.path.join("output/subtitles", f"{clip_id}.srt")
    if not os.path.exists(srt_file):
        raise HTTPException(status_code=404, detail="SRT subtitles not found")
    return FileResponse(srt_file, media_type="text/plain", filename=f"{clip_id}.srt")

@app.get("/api/clips/{clip_id}/ass")
def get_clip_ass(clip_id: str):
    """Downloads ASS subtitle file."""
    ass_file = os.path.join("output/subtitles", f"{clip_id}.ass")
    if not os.path.exists(ass_file):
        raise HTTPException(status_code=404, detail="ASS subtitles not found")
    return FileResponse(ass_file, media_type="text/plain", filename=f"{clip_id}.ass")

@app.get("/api/download/{clip_id}")
def download_clip(clip_id: str):
    """Downloads individual clip MP4."""
    clip_file = os.path.join("output/clips", f"{clip_id}.mp4")
    if not os.path.exists(clip_file):
        raise HTTPException(status_code=404, detail="Clip file not found")
    return FileResponse(
        clip_file,
        media_type="video/mp4",
        filename=f"GTA6_Viral_{clip_id}.mp4"
    )

@app.get("/api/download_all/{job_id}")
def download_all_clips(job_id: str):
    """Downloads ZIP archive with all clips and metadata."""
    zip_path = pipeline.create_zip_package(job_id)
    if not zip_path or not os.path.exists(zip_path):
        raise HTTPException(status_code=404, detail="Could not create clips ZIP bundle")
    return FileResponse(
        zip_path,
        media_type="application/zip",
        filename=f"GTA6_Viral_Clips_{job_id}.zip"
    )

@app.delete("/api/clips/{clip_id}")
def delete_clip(clip_id: str):
    """Deletes a clip, its associated subtitle/thumbnail files, and removes it from job state."""
    mp4_file = os.path.join("output/clips", f"{clip_id}.mp4")
    thumb_file = os.path.join("output/clips", f"{clip_id}.jpg")
    ass_file = os.path.join("output/subtitles", f"{clip_id}.ass")
    srt_file = os.path.join("output/subtitles", f"{clip_id}.srt")
    vtt_file = os.path.join("output/subtitles", f"{clip_id}.vtt")
    for f in [mp4_file, thumb_file, ass_file, srt_file, vtt_file]:
        if os.path.exists(f):
            try:
                os.remove(f)
            except Exception:
                pass

    modified = False
    for j in pipeline.jobs.values():
        orig_clips = j.get("clips") or []
        filtered = [c for c in orig_clips if c.get("id") != clip_id]
        if len(filtered) != len(orig_clips):
            j["clips"] = filtered
            modified = True
    if modified:
        pipeline._save_jobs()

    return {"status": "deleted", "clip_id": clip_id}

# Mount static files for web UI
app.mount("/", StaticFiles(directory="static", html=True), name="static")
