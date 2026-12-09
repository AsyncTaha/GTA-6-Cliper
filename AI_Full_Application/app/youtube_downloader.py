import os
import re
import yt_dlp
from typing import Dict, Any, Callable, Optional
from app.ffmpeg_utils import get_ffmpeg_path

class YouTubeDownloader:
    """Downloads YouTube videos or livestreams with progress reporting and subtitles."""

    def __init__(self, download_dir: str = "output/temp"):
        self.download_dir = download_dir
        os.makedirs(download_dir, exist_ok=True)

    def download(self, url: str, progress_callback: Optional[Callable[[Dict[str, Any]], None]] = None) -> Dict[str, Any]:
        """Downloads YouTube video and any available subtitles."""
        downloaded_file = None
        info_dict = {}
        ffmpeg_bin = get_ffmpeg_path()
        ffmpeg_dir = os.path.dirname(os.path.abspath(ffmpeg_bin))

        # Ensure PATH includes ffmpeg directory
        if ffmpeg_dir not in os.environ.get("PATH", ""):
            os.environ["PATH"] = ffmpeg_dir + os.pathsep + os.environ.get("PATH", "")

        def _hook(d):
            if d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                downloaded = d.get("downloaded_bytes") or 0
                percent = round((downloaded / total * 100), 1) if total > 0 else 0
                speed = d.get("speed") or 0
                eta = d.get("eta") or 0
                if progress_callback:
                    progress_callback({
                        "percent": percent,
                        "downloaded": downloaded,
                        "total": total,
                        "speed": speed,
                        "eta": eta
                    })
            elif d.get("status") == "finished":
                if progress_callback:
                    progress_callback({"percent": 100.0, "status": "processing"})

        ydl_opts = {
            "format": "bestvideo[ext=mp4][height<=1080]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best",
            "outtmpl": os.path.join(self.download_dir, "%(id)s.%(ext)s"),
            "merge_output_format": "mp4",
            "ffmpeg_location": ffmpeg_bin,
            "writesubtitles": True,
            "writeautomaticsub": True,
            "subtitleslangs": ["en", "en-US", "en-orig"],
            "subtitlesformat": "srt/vtt/best",
            "progress_hooks": [_hook],
            "quiet": False,
            "no_warnings": False,
            "nocheckcertificate": True
        }

        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            info_dict = info or {}
            video_id = info_dict.get("id", "video")
            ext = info_dict.get("ext", "mp4")
            downloaded_file = os.path.join(self.download_dir, f"{video_id}.{ext}")

            if not os.path.exists(downloaded_file):
                # Search matching files
                for f in os.listdir(self.download_dir):
                    if f.startswith(video_id) and f.endswith((".mp4", ".mkv", ".webm")):
                        downloaded_file = os.path.join(self.download_dir, f)
                        break

            # Search for downloaded subtitles
            subtitles_file = None
            for f in os.listdir(self.download_dir):
                if f.startswith(video_id) and f.endswith((".srt", ".vtt", ".ass")):
                    subtitles_file = os.path.join(self.download_dir, f)
                    break

        return {
            "file_path": downloaded_file,
            "subtitles_path": subtitles_file,
            "title": info_dict.get("title", "YouTube Video"),
            "duration": info_dict.get("duration", 0),
            "uploader": info_dict.get("uploader", "")
        }
