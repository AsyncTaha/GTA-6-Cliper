import os
import subprocess
import cv2
import numpy as np
from typing import List, Dict, Any, Tuple, Optional
from app.ffmpeg_utils import get_ffmpeg_path

class SceneAnalyzer:
    """Fast, memory-efficient visual dynamics, motion analysis, and streamer webcam detector."""

    def __init__(self):
        cascade_path = cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'
        self.face_cascade = cv2.CascadeClassifier(cascade_path) if os.path.exists(cascade_path) else None

    def detect_facecam(self, video_path: str, duration: float) -> Dict[str, Any]:
        """Samples frames at 3 different checkpoints to detect streamer facecam corner."""
        if not self.face_cascade or duration <= 10.0:
            return {"detected": False, "corner": None, "confidence": 0.0}

        sample_points = [duration * 0.20, duration * 0.50, duration * 0.80]
        corner_hits = {"top_left": 0, "top_right": 0, "bottom_left": 0, "bottom_right": 0}
        total_checks = 0

        ffmpeg_exe = get_ffmpeg_path()
        for t in sample_points:
            cmd = [
                ffmpeg_exe, "-ss", str(t), "-i", video_path,
                "-frames:v", "1", "-vf", "scale=640:360",
                "-f", "rawvideo", "-pix_fmt", "bgr24", "-"
            ]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            if len(res.stdout) == 640 * 360 * 3:
                frame = np.frombuffer(res.stdout, dtype=np.uint8).reshape((360, 640, 3))
                h, w, _ = frame.shape
                cw, ch = int(w * 0.32), int(h * 0.38)
                corners = {
                    "top_left": frame[0:ch, 0:cw],
                    "top_right": frame[0:ch, w - cw:w],
                    "bottom_left": frame[h - ch:h, 0:cw],
                    "bottom_right": frame[h - ch:h, w - cw:w]
                }
                total_checks += 1
                for c_name, crop in corners.items():
                    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
                    faces = self.face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(30, 30))
                    if len(faces) > 0:
                        corner_hits[c_name] += 1

        if total_checks > 0:
            for corner, hits in corner_hits.items():
                if hits >= 2:  # Found in at least 2 of 3 checkpoints
                    return {"detected": True, "corner": corner, "confidence": round((hits / total_checks) * 100, 1)}

        return {"detected": False, "corner": None, "confidence": 0.0}

    def analyze_window_motion(self, video_path: str, start_sec: float, duration_sec: float) -> Dict[str, Any]:
        """Rapidly samples frames across a candidate window to compute motion intensity and scene cuts."""
        ffmpeg_exe = get_ffmpeg_path()
        # Extract 1 frame per second for the window at 320x180
        num_frames = max(2, int(duration_sec))
        cmd = [
            ffmpeg_exe, "-ss", str(max(0.0, start_sec)), "-i", video_path,
            "-t", str(duration_sec), "-vf", f"fps=1,scale=320:180",
            "-f", "rawvideo", "-pix_fmt", "gray", "-"
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        frame_bytes = 320 * 180
        total_extracted = len(res.stdout) // frame_bytes
        if total_extracted < 2:
            return {"motion_score": 50.0, "scene_cuts": 0, "is_static": False}

        frames = [
            np.frombuffer(res.stdout[i * frame_bytes:(i + 1) * frame_bytes], dtype=np.uint8).reshape((180, 320))
            for i in range(total_extracted)
        ]

        diffs = []
        scene_cuts = 0
        for i in range(1, len(frames)):
            diff = cv2.absdiff(frames[i], frames[i - 1])
            m = float(np.mean(diff))
            diffs.append(m)
            if m > 45.0:
                scene_cuts += 1

        avg_diff = float(np.mean(diffs)) if diffs else 15.0
        motion_score = min(100.0, max(10.0, avg_diff * 3.5))
        is_static = avg_diff < 1.5

        return {
            "motion_score": round(motion_score, 1),
            "scene_cuts": scene_cuts,
            "is_static": is_static
        }
