import os
import sys
import re
import subprocess
import shutil
from typing import Dict, Any, Optional
import cv2

try:
    import imageio_ffmpeg
    DEFAULT_FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
except Exception:
    DEFAULT_FFMPEG = shutil.which("ffmpeg") or "ffmpeg"

# Ensure bin/ffmpeg.exe exists and is placed in PATH
BIN_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "bin"))
os.makedirs(BIN_DIR, exist_ok=True)
BIN_FFMPEG = os.path.join(BIN_DIR, "ffmpeg.exe")

if not os.path.exists(BIN_FFMPEG) and os.path.exists(DEFAULT_FFMPEG):
    try:
        shutil.copyfile(DEFAULT_FFMPEG, BIN_FFMPEG)
    except Exception:
        pass

# Add BIN_DIR to PATH so any tool (yt-dlp, subprocess) discovers it
if BIN_DIR not in os.environ.get("PATH", ""):
    os.environ["PATH"] = BIN_DIR + os.pathsep + os.environ.get("PATH", "")

def get_ffmpeg_path() -> str:
    """Returns absolute path to ffmpeg executable."""
    if os.path.exists(BIN_FFMPEG):
        return BIN_FFMPEG
    if os.path.exists(DEFAULT_FFMPEG):
        return DEFAULT_FFMPEG
    which_ffmpeg = shutil.which("ffmpeg")
    if which_ffmpeg:
        return which_ffmpeg
    return DEFAULT_FFMPEG

def run_ffmpeg(args: list, check: bool = True, capture_output: bool = True) -> subprocess.CompletedProcess:
    """Run an ffmpeg command line."""
    ffmpeg_exe = get_ffmpeg_path()
    full_cmd = [ffmpeg_exe] + args
    result = subprocess.run(
        full_cmd,
        stdout=subprocess.PIPE if capture_output else None,
        stderr=subprocess.PIPE if capture_output else None,
        text=True,
        errors="replace"
    )
    if check and result.returncode != 0:
        err_msg = result.stderr[-1000:] if result.stderr else "Unknown FFmpeg error"
        raise RuntimeError(f"FFmpeg command failed with code {result.returncode}:\n{err_msg}")
    return result

def get_video_metadata(video_path: str) -> Dict[str, Any]:
    """Extracts width, height, fps, duration, and frame count from video file."""
    if not os.path.exists(video_path):
        raise FileNotFoundError(f"Video file not found: {video_path}")
    
    cap = cv2.VideoCapture(video_path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 1920)
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 1080)
    cap.release()
    
    duration = 0.0
    try:
        ffmpeg_exe = get_ffmpeg_path()
        res = subprocess.run([ffmpeg_exe, "-i", video_path], stderr=subprocess.PIPE, text=True, errors="replace")
        dur_match = re.search(r"Duration:\s*(\d+):(\d+):(\d+\.\d+)", res.stderr)
        if dur_match:
            h, m, s = dur_match.groups()
            duration = int(h) * 3600 + int(m) * 60 + float(s)
    except Exception:
        pass
    
    if duration <= 0 and fps > 0 and frame_count > 0:
        duration = frame_count / fps
        
    return {
        "path": video_path,
        "width": width,
        "height": height,
        "fps": round(fps, 2),
        "duration": round(duration, 2),
        "frame_count": int(frame_count)
    }

def extract_audio(video_path: str, output_wav_path: str, sample_rate: int = 16000) -> str:
    """Extracts high quality mono WAV audio at given sample rate."""
    os.makedirs(os.path.dirname(os.path.abspath(output_wav_path)), exist_ok=True)
    args = [
        "-y",
        "-i", video_path,
        "-vn",
        "-ac", "1",
        "-ar", str(sample_rate),
        output_wav_path
    ]
    run_ffmpeg(args)
    return output_wav_path

def extract_thumbnail(video_path: str, timestamp_sec: float, output_img_path: str, width: int = 480) -> str:
    """Extracts a high quality thumbnail JPEG from video at timestamp."""
    os.makedirs(os.path.dirname(os.path.abspath(output_img_path)), exist_ok=True)
    args = [
        "-y",
        "-ss", str(max(0.0, timestamp_sec)),
        "-i", video_path,
        "-frames:v", "1",
        "-q:v", "2",
        "-vf", f"scale={width}:-1",
        output_img_path
    ]
    run_ffmpeg(args)
    return output_img_path
