import os
import subprocess
from typing import Dict, Any, Optional
from app.ffmpeg_utils import get_ffmpeg_path, run_ffmpeg

def escape_subtitles_filter_path(path: str) -> str:
    """Escapes Windows path for FFmpeg subtitles filter syntax."""
    # Convert all backslashes to forward slashes
    clean = os.path.abspath(path).replace("\\", "/")
    # Escape colon for ffmpeg filter: e.g. C: -> C\\:
    if len(clean) > 1 and clean[1] == ":":
        clean = clean[0] + r"\:" + clean[2:]
    return clean

class VideoEditor:
    """Edits, crops into vertical 9:16 format, and burns animated subtitles into clips."""

    def __init__(self, output_dir: str = "output/clips"):
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)

    def render_clip(
        self,
        source_video: str,
        start_sec: float,
        end_sec: float,
        output_filename: str,
        layout: str = "blurred_background",
        subtitles_path: Optional[str] = None,
        facecam_info: Optional[Dict[str, Any]] = None,
        target_width: int = 1080,
        target_height: int = 1920
    ) -> str:
        """
        Renders a 9:16 vertical short-form clip from source video.
        Layouts:
          - 'blurred_background': 1080x1920 blurred fill with sharp 16:9 gameplay centered
          - 'smart_center_crop': 1080x1920 full screen center crop
          - 'split_screen': facecam / reaction at top, gameplay below
        """
        out_path = os.path.join(self.output_dir, output_filename)
        duration = max(1.0, end_sec - start_sec)

        # Build FFmpeg video filter chain
        if layout == "smart_center_crop":
            # Direct 9:16 center crop
            vf_filters = [
                f"crop=ih*9/16:ih:(iw-ih*9/16)/2:0",
                f"scale={target_width}:{target_height}"
            ]
            if subtitles_path and os.path.exists(subtitles_path):
                esc_sub = escape_subtitles_filter_path(subtitles_path)
                vf_filters.append(f"subtitles='{esc_sub}'")
            filter_arg = ["-vf", ",".join(vf_filters)]

        elif layout == "split_screen" and facecam_info and facecam_info.get("detected"):
            # Split screen layout: Top 38% is facecam crop, Bottom 62% is gameplay
            corner = facecam_info.get("corner", "top_left")
            # Filter graph for split screen
            esc_sub = escape_subtitles_filter_path(subtitles_path) if (subtitles_path and os.path.exists(subtitles_path)) else None
            sub_filter = f",subtitles='{esc_sub}'" if esc_sub else ""

            # Define facecam crop based on corner
            if corner == "top_left":
                cam_crop = "crop=iw*0.28:ih*0.35:0:0"
            elif corner == "top_right":
                cam_crop = "crop=iw*0.28:ih*0.35:iw*0.72:0"
            elif corner == "bottom_left":
                cam_crop = "crop=iw*0.28:ih*0.35:0:ih*0.65"
            else:
                cam_crop = "crop=iw*0.28:ih*0.35:iw*0.72:ih*0.65"

            fc_graph = (
                f"[0:v]split=2[bg][fg];"
                f"[bg]scale={target_width}:{target_height}:force_original_aspect_ratio=increase,crop={target_width}:{target_height},boxblur=20:5,eq=brightness=-0.15[bg_blur];"
                f"[fg]{cam_crop},scale={target_width}:680:force_original_aspect_ratio=increase,crop={target_width}:680[cam];"
                f"[fg]crop=ih*9/16:ih:(iw-ih*9/16)/2:0,scale={target_width}:1240[game];"
                f"[bg_blur][cam]overlay=0:0[tmp];"
                f"[tmp][game]overlay=0:680{sub_filter}[outv]"
            )
            filter_arg = ["-filter_complex", fc_graph, "-map", "[outv]", "-map", "0:a"]

        else:
            # Default: blurred_background (Industry standard for gaming TikToks / Shorts)
            # 1. Background: scale up, crop to 1080x1920, heavy blur, slightly darkened
            # 2. Foreground: sharp 16:9 gameplay centered (1080x608)
            # 3. Subtitles burned on top
            esc_sub = escape_subtitles_filter_path(subtitles_path) if (subtitles_path and os.path.exists(subtitles_path)) else None
            sub_filter = f",subtitles='{esc_sub}'" if esc_sub else ""

            fc_graph = (
                f"[0:v]split=2[bg][fg];"
                f"[bg]scale={target_width}:{target_height}:force_original_aspect_ratio=increase,crop={target_width}:{target_height},boxblur=22:6,eq=brightness=-0.10[bg_blur];"
                f"[fg]scale={target_width}:-1[fg_sharp];"
                f"[bg_blur][fg_sharp]overlay=(W-w)/2:(H-h)/2{sub_filter}[outv]"
            )
            filter_arg = ["-filter_complex", fc_graph, "-map", "[outv]", "-map", "0:a"]

        cmd = [
            "-y",
            "-ss", str(max(0.0, start_sec)),
            "-to", str(end_sec),
            "-i", source_video
        ] + filter_arg + [
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "22",
            "-c:a", "aac",
            "-b:a", "192k",
            "-movflags", "+faststart",
            out_path
        ]

        run_ffmpeg(cmd)

        # Generate thumbnail for this rendered clip
        thumb_name = os.path.splitext(output_filename)[0] + ".jpg"
        thumb_path = os.path.join(self.output_dir, thumb_name)
        try:
            # Pick thumbnail at middle of clip
            thumb_time = max(0.0, start_sec + (duration / 2.0))
            thumb_cmd = [
                "-y",
                "-ss", str(thumb_time),
                "-i", source_video,
                "-frames:v", "1",
                "-q:v", "2",
                "-vf", "scale=540:960:force_original_aspect_ratio=increase,crop=540:960",
                thumb_path
            ]
            run_ffmpeg(thumb_cmd)
        except Exception:
            pass

        return out_path
