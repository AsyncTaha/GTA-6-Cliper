import os
import re
from typing import List, Dict, Any, Optional

def format_ass_time(seconds: float) -> str:
    """Format seconds into ASS timestamp H:MM:SS.cs"""
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h}:{m:02d}:{s:05.2f}"

def format_srt_time(seconds: float) -> str:
    """Format seconds into SRT timestamp HH:MM:SS,mmm"""
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int(round((seconds - int(seconds)) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

def format_vtt_time(seconds: float) -> str:
    """Format seconds into VTT timestamp HH:MM:SS.mmm"""
    seconds = max(0.0, seconds)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int(round((seconds - int(seconds)) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"

COLOR_PALETTES = {
    "yellow": {"highlight": "&H0000FFFF", "primary": "&H00FFFFFF"},  # Neon Yellow active, White text
    "green":  {"highlight": "&H0000FF55", "primary": "&H00FFFFFF"},  # Neon Green active, White text
    "cyan":   {"highlight": "&H00FFFF00", "primary": "&H00FFFFFF"},  # Electric Cyan active, White text
    "pink":   {"highlight": "&H00852AFF", "primary": "&H00FFFFFF"},  # Vice City Pink active, White text
    "white":  {"highlight": "&H00FFFFFF", "primary": "&H00CCCCCC"},  # Clean White Minimal
}

class SubtitleGenerator:
    """Generates professional, punchy Shorts-style ASS, SRT, and VTT subtitles with word highlighting."""

    def __init__(
        self,
        font_name: str = "Arial",
        font_size: int = 64,
        color_scheme: str = "yellow",
        outline_color: str = "&H00000000",
        outline_width: float = 4.5,
        shadow_width: float = 2.0,
        margin_v: int = 380,
        words_per_line: int = 3
    ):
        self.font_name = font_name
        self.font_size = font_size
        palette = COLOR_PALETTES.get(color_scheme, COLOR_PALETTES["yellow"])
        self.primary_color = palette["primary"]
        self.highlight_color = palette["highlight"]
        self.outline_color = outline_color
        self.outline_width = outline_width
        self.shadow_width = shadow_width
        self.margin_v = margin_v
        self.words_per_line = words_per_line

    def _extract_relative_words(self, clip_transcripts: List[Dict[str, Any]], clip_start: float) -> List[Dict[str, Any]]:
        words_list = []
        for seg in clip_transcripts:
            words = seg.get("words", [])
            if words:
                for w in words:
                    rel_start = max(0.0, w["start"] - clip_start)
                    rel_end = max(rel_start + 0.12, w["end"] - clip_start)
                    words_list.append({
                        "word": w["word"].strip().upper(),
                        "start": rel_start,
                        "end": rel_end
                    })
            else:
                text_words = seg.get("text", "").strip().split()
                if not text_words:
                    continue
                seg_s = max(0.0, seg.get("start", 0.0) - clip_start)
                seg_e = max(seg_s + 0.4, seg.get("end", 0.0) - clip_start)
                step = (seg_e - seg_s) / max(1, len(text_words))
                for idx, tw in enumerate(text_words):
                    words_list.append({
                        "word": tw.upper(),
                        "start": seg_s + idx * step,
                        "end": seg_s + (idx + 1) * step
                    })
        return words_list

    def generate_ass(
        self,
        clip_transcripts: List[Dict[str, Any]],
        clip_start: float,
        output_ass_path: str
    ) -> str:
        """Generates Advanced SubStation Alpha (.ass) file with active-word bounce and highlight."""
        os.makedirs(os.path.dirname(os.path.abspath(output_ass_path)), exist_ok=True)
        words_list = self._extract_relative_words(clip_transcripts, clip_start)

        chunks = []
        for i in range(0, len(words_list), self.words_per_line):
            chunk = words_list[i:i + self.words_per_line]
            chunks.append(chunk)

        ass_lines = [
            "[Script Info]",
            "ScriptType: v4.00+",
            "PlayResX: 1080",
            "PlayResY: 1920",
            "WrapStyle: 0",
            "ScaledBorderAndShadow: yes",
            "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            f"Style: Default,{self.font_name},{self.font_size},{self.primary_color},&H000000FF,{self.outline_color},&H80000000,-1,0,0,0,100,100,1,0,1,{self.outline_width},{self.shadow_width},2,50,50,{self.margin_v},1",
            "",
            "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"
        ]

        for chunk in chunks:
            if not chunk:
                continue
            chunk_end = chunk[-1]["end"] + 0.30
            for word_idx, current_word in enumerate(chunk):
                start_t = current_word["start"]
                if word_idx + 1 < len(chunk):
                    end_t = max(start_t + 0.10, chunk[word_idx + 1]["start"])
                else:
                    end_t = max(start_t + 0.15, chunk_end)

                start_str = format_ass_time(start_t)
                end_str = format_ass_time(end_t)

                formatted_words = []
                for idx, w in enumerate(chunk):
                    if idx == word_idx:
                        formatted_words.append(r"{\c" + self.highlight_color + r"\fscx110\fscy110}" + w["word"] + r"{\fscx100\fscy100\c" + self.primary_color + r"}")
                    else:
                        formatted_words.append(w["word"])

                dialogue_text = " ".join(formatted_words)
                ass_lines.append(f"Dialogue: 0,{start_str},{end_str},Default,,0,0,0,,{dialogue_text}")

        with open(output_ass_path, "w", encoding="utf-8") as f:
            f.write("\n".join(ass_lines))

        return output_ass_path

    def generate_srt(
        self,
        clip_transcripts: List[Dict[str, Any]],
        clip_start: float,
        output_srt_path: str
    ) -> str:
        """Generates standard SubRip (.srt) subtitle file."""
        os.makedirs(os.path.dirname(os.path.abspath(output_srt_path)), exist_ok=True)
        words_list = self._extract_relative_words(clip_transcripts, clip_start)

        chunks = []
        for i in range(0, len(words_list), self.words_per_line):
            chunk = words_list[i:i + self.words_per_line]
            chunks.append(chunk)

        srt_blocks = []
        for idx, chunk in enumerate(chunks, 1):
            if not chunk:
                continue
            start_t = chunk[0]["start"]
            end_t = chunk[-1]["end"] + 0.25
            text = " ".join([w["word"] for w in chunk])
            srt_blocks.append(f"{idx}\n{format_srt_time(start_t)} --> {format_srt_time(end_t)}\n{text}\n")

        with open(output_srt_path, "w", encoding="utf-8") as f:
            f.write("\n".join(srt_blocks))

        return output_srt_path

    def generate_vtt(
        self,
        clip_transcripts: List[Dict[str, Any]],
        clip_start: float,
        output_vtt_path: str
    ) -> str:
        """Generates WebVTT (.vtt) file for browser HTML5 video track captions."""
        os.makedirs(os.path.dirname(os.path.abspath(output_vtt_path)), exist_ok=True)
        words_list = self._extract_relative_words(clip_transcripts, clip_start)

        chunks = []
        for i in range(0, len(words_list), self.words_per_line):
            chunk = words_list[i:i + self.words_per_line]
            chunks.append(chunk)

        vtt_lines = ["WEBVTT\n"]
        for idx, chunk in enumerate(chunks, 1):
            if not chunk:
                continue
            start_t = chunk[0]["start"]
            end_t = chunk[-1]["end"] + 0.25
            text = " ".join([w["word"] for w in chunk])
            vtt_lines.append(f"{idx}\n{format_vtt_time(start_t)} --> {format_vtt_time(end_t)}\n{text}\n")

        with open(output_vtt_path, "w", encoding="utf-8") as f:
            f.write("\n".join(vtt_lines))

        return output_vtt_path
