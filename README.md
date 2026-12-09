# GTA-6-Cliper

An AI-powered viral short-form video clipping system that combines a full-stack FastAPI web application (`AI_Full_Application`) with a multimodal Gemini Vision gameplay evaluation and 24-factor ranking engine (`GTA6_Local_Annotation_Workspace`).

---

## Overview

`GTA-6-Cliper` processes long gaming streams, uploaded recordings, or YouTube videos to discover, evaluate, rank, and render ready-to-upload `9:16` vertical Shorts/Reels with synchronized animated subtitles and content-aware metadata.

### Repository Structure

```text
GTA6_Clipping_AI_Project/
├── AI_Full_Application/                  # Primary FastAPI web app, orchestrator & 9:16 renderer
│   ├── app/
│   │   ├── server.py                     # FastAPI REST endpoints & static Web UI server
│   │   ├── pipeline.py                   # End-to-end 9-phase orchestration pipeline
│   │   ├── gta6_engine_adapter.py        # Adapter connecting Gemini Vision & 24-factor ranking
│   │   ├── virality_engine.py            # Candidate discovery, NMS & adaptive clip selection
│   │   ├── metadata_generator.py         # Content-aware Shorts title, hook & hashtag synthesis
│   │   ├── audio_analyzer.py             # Audio RMS excitement curve & transient peak detection
│   │   ├── scene_analyzer.py             # OpenCV facecam corner detection & motion analysis
│   │   ├── transcription.py              # faster-whisper word-level transcription & NLP cues
│   │   ├── subtitles.py                  # ASS (word-by-word highlight), SRT & VTT generation
│   │   ├── video_editor.py               # FFmpeg 9:16 vertical framing & thumbnail extraction
│   │   ├── youtube_downloader.py         # yt-dlp video & subtitle ingestion
│   │   └── ffmpeg_utils.py               # FFmpeg binary resolution & media probing
│   ├── static/                           # Web UI (index.html, app.js, style.css)
│   ├── run.py                            # Localhost server launcher (http://127.0.0.1:8000)
│   ├── test_pipeline.py                  # Synchronous CLI pipeline test runner
│   └── requirements.txt
└── GTA6_Local_Annotation_Workspace/      # Multimodal pre-annotation & ranking engine
    └── GTA6_Local_Annotation_Workspace/
        ├── config/                       # ai_providers.json, preannotate_policy.json, targets.json
        ├── scripts/                      # preann_lib.py, preannotate.py, rank_candidates.py, etc.
        ├── docs/                         # Workflow, annotation & Windows setup guides
        └── templates/                    # CSV sheet templates
```

---

## Key Features

### 1. Multimodal Gemini Vision Gameplay Analysis
- **Frame + Transcript Evaluation:** Extracts representative JPEG frames (`4` frames at `448px` width by default via `preann_lib.py`) alongside time-windowed Whisper transcript context and sends them to Gemini Vision (`gemini-3.5-flash-lite` via `GeminiNativeProvider`).
- **24-Factor Weighted Scoring:** Preserves the exact 24 weights and completeness penalty (`score * (0.85 + 0.15 * completeness)`) from `rank_candidates.py` across attributes such as `hook_strength`, `action`, `chaos`, `surprise`, `humor`, `suspense`, `emotional_reaction`, `replay_potential`, `shareability`, `payoff_strength`, and short-form readiness booleans.
- **Transparent Fallback:** When no API key is configured or a Gemini request fails/times out/returns malformed output, the pipeline transparently falls back to local audio/motion/NLP heuristics and marks clips with `HEURISTIC FALLBACK` instead of presenting heuristic scores as Gemini AI results.

### 2. Multi-Source Ingestion
- **Local File Path:** Process local `.mp4`, `.mkv`, `.mov`, `.avi`, or `.webm` recordings directly.
- **Drag-and-Drop Web Upload:** Upload local videos through the browser UI (`/api/upload`).
- **YouTube URL Ingestion:** Download and merge up to 1080p streams and subtitles via `yt-dlp` (`/api/analyze` with `source_type="youtube"`).

### 3. Intelligent Candidate Selection & Ranking
- **Audio & Motion Signal Probing:** Scans 16 kHz mono audio for RMS excitement spikes and transient reactions (`AudioAnalyzer`) and checks motion/scene cuts (`SceneAnalyzer`).
- **Non-Maximum Suppression (NMS) & Adaptive Clip Count:** Prevents overlapping/duplicate clips and automatically adapts to short videos (displaying an inline UI notice when a video's duration cannot fit the requested minimum clip count).
- **Chronological Playback with Preserved Rank:** Displays clips in timeline order while preserving each clip's `#rank` (`1` = highest score), including backward-compatible derived display ranks for older stored jobs.

### 4. Vertical 9:16 Video Rendering & Animated Subtitles
- **Three 9:16 Framing Modes (`1080x1920`):**
  - `blurred_background`: Centered sharp `16:9` gameplay over a blurred darkened background.
  - `smart_center_crop`: Full-screen `9:16` center crop.
  - `split_screen`: Detected streamer webcam cropped at top (`1080x680`) with gameplay below (`1080x1240`).
- **Word-by-Word Karaoke Subtitles:** Generates `.ass` (word-highlighted burn-in with 5 color schemes and selectable font sizes), `.srt`, and `.vtt` tracks synchronized to clip-relative timestamps.

### 5. Content-Aware Metadata & Export
- **Content-Aware Titles, Hooks & Hashtags:** `MetadataGenerator` inspects observed visual rationale, `main_event`, and transcript context to tailor GTA 6 metadata when GTA 6 is evidenced, identify other supported games when evidenced, and generate neutral metadata for real-life or uncertain footage without falsely labeling it as GTA 6.
- **One-Click ZIP Bundle:** Packages rendered `.mp4` clips, `.jpg` thumbnails, `.ass` subtitles, and `metadata.json` via `/api/download_all/{job_id}`.

### 6. Reliability, Caching & Security
- **Fingerprinted Caching:** Evaluates each video window using a fast file fingerprint (`size` + head/tail 64 KB SHA-1) stored in `output/temp/gta6_eval_cache.json` and `output/temp/metadata_cache.json` to avoid duplicate Gemini API calls without cross-video collisions.
- **Secret Protection:** `GEMINI_API_KEY` is read from the environment or held only in memory for active jobs—never written to `jobs.json`, caches, logs, or API responses.
- **8 GB RAM Friendly:** Uses sequential candidate evaluation, single-worker background job execution, temporary frame cleanup, and `faster-whisper` (`tiny`/`base` `int8` CPU inference).

---

## Setup & Running on Windows

### Prerequisites
- Python 3.11+
- `ffmpeg` (auto-resolved via `imageio-ffmpeg`, `AI_Full_Application/bin/ffmpeg.exe`, or system `PATH`)
- Optional: A Google Gemini API key for multimodal vision evaluation and AI metadata generation

### Installation
```powershell
cd AI_Full_Application
pip install -r requirements.txt
```

### Run the Web Application
```powershell
cd AI_Full_Application
$env:GEMINI_API_KEY="your-gemini-api-key"   # Optional (runs heuristic fallback if omitted)
python run.py
```
Open **[http://127.0.0.1:8000](http://127.0.0.1:8000)** in your browser (interactive API docs at `http://127.0.0.1:8000/docs`).

### Run CLI Pipeline Test
```powershell
cd AI_Full_Application
python test_pipeline.py
```
