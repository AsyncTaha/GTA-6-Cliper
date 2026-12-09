# Windows 11 setup guide (install only what you need)

Nothing here has been run on your machine. The scripts were tested on Linux with synthetic files only; they use `pathlib` and standard libraries and should work on Windows 11, but Windows itself is untested - report any error and I will fix it.

## Pick your tier
| Tier | What you can do | What to install | Needs internet? |
|---|---|---|---|
| **0 - Minimum** | Register videos, import transcripts **you already have**, mark moments by hand, build the queue, annotate, validate, report | **Python 3.10+ only** (no pip packages) | No |
| **1 - Audio peaks (optional)** | Find loud-moment candidates in local video files; read durations from files | `pip install av numpy` | Only to install |
| **2 - Local transcription (optional)** | Create a machine transcript for videos that have none (CPU) | `pip install faster-whisper` | Once, to download the model |
| **3 - Frames + AI-assisted pre-annotation (optional)** | Extract frames, build a review report, optionally get unverified AI suggestions | `pip install av pillow` (frames); optional local model via Ollama/LM Studio | Only to install; AI can be fully local |
| **Stage 4 training** | Train the ranking model after labeling | `pip install -r ..\GTA6_Clip_Ranking_Model\requirements.txt` | Only to install |

If you already have transcripts (or you are happy to type timestamps of moments you know), **stay on Tier 0**. You do not need FFmpeg, a GPU, or any cloud service. PyAV (Tier 1/2) ships its own FFmpeg libraries.

## 1. Install Python (Tier 0)
1. Download Python 3.10 or newer from python.org and run the installer. **Tick "Add python.exe to PATH".**
2. Open PowerShell and check: `python --version`
3. Open PowerShell **in the workspace folder** (File Explorer: open `GTA6_Local_Annotation_Workspace`, click the address bar, type `powershell`, Enter).

Optional isolation (recommended if you install packages):
```
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```
If PowerShell refuses with an execution-policy error: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, then activate again.

## 2. Optional Tier 1 (audio peaks)
```
pip install av numpy
```

## 3. Optional Tier 2 (local transcription)
```
pip install faster-whisper
```
Model choice for an 8 GB RAM laptop (CPU, int8). Sizes and speeds are approximate guidance, **not measured on your machine** - test with `--limit 1` and watch Task Manager:
| Model | Roughly | Use when |
|---|---|---|
| `tiny.en` | ~75 MB download, fastest, lowest accuracy | quick tests |
| `base.en` | ~150 MB, good default | most videos |
| `small.en` | ~500 MB, better accuracy, slower; typically fits comfortably in 8 GB | important videos |
| `medium`, `large*` | not recommended on 8 GB / CPU | - |
Use the `.en` models for English; use `base`/`small` with `--language auto` for other languages. The first run downloads the model from Hugging Face to your PC. For fully offline use, download a CTranslate2 model folder yourself and pass its path as `--model`.
Tips: close other heavy programs; start with `--limit 1`; transcribing a long video takes a long time on CPU (the script prints how long each video took relative to its length).

## 3b. Optional Tier 3 (pre-annotation)
See `docs\PREANNOTATION.md` for exact commands. Minimum: nothing for the no-AI mode; `pip install av pillow` for frames.

## 4. Stage 4 training packages (only when you have labels)
```
pip install -r ..\GTA6_Clip_Ranking_Model\requirements.txt
```
(numpy, pandas, scikit-learn >= 1.6, scipy, joblib; all CPU-only.)

## 5. Video player
Any player works. For jumping to a timestamp, VLC supports `vlc --start-time=SECONDS "C:\path\video.mp4"`; otherwise open the file and seek to the `start_hms` value.

## Disk and memory
The scripts store only small JSON/CSV files in `work\`. Videos stay wherever you keep them; nothing is copied or uploaded. All processing is local.

## Rights and terms
Use only videos and transcripts you have the right to analyze (your own recordings, content you have permission for, or other material you are entitled to use). Downloading or scraping platform content may violate its terms; this workspace does not download videos. Machine transcripts are for finding moments and as hints only.
