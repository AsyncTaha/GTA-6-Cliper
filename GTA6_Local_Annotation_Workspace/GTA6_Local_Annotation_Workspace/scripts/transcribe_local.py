#!/usr/bin/env python3
"""OPTIONAL STEP 2b - Transcribe local video files on your CPU with faster-whisper (only needed for videos that have no transcript).

    pip install faster-whisper
    python scripts\\transcribe_local.py --model base.en --limit 3        # try 3 videos first

Why faster-whisper: CPU-friendly (int8), small memory use, and it decodes video files itself through the bundled PyAV (no separate ffmpeg install needed).
Model guidance for an 8 GB RAM laptop (approximate; measure on your own machine with --limit 1):
  tiny.en  smallest/fastest, least accurate      base.en  good default      small.en  noticeably better, slower, still fits in 8 GB
  medium and large models are not recommended on 8 GB RAM / CPU (slow, memory-heavy).
The first run downloads the chosen model from Hugging Face to your machine (needs internet once). For fully offline use, download a CTranslate2 model
folder yourself and pass its path as --model.
Output: work\\transcripts\\<video_key>.json (+ .meta.json with origin = asr_faster-whisper:<model>). MACHINE transcripts contain errors (game audio, music,
accents, slang): they are used only to find candidate moments and as a hint; the annotator must still watch the moment. Never treat them as verified text.
Resumable: videos that already have a transcript are skipped (use --redo to overwrite). Nothing is sent anywhere; processing is local."""
import argparse, csv, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wslib as L


def transcribe_video(model, path, language="en", vad=True, beam_size=1):
    """Returns (cues, info). Segment-level timestamps from the model; empty/whitespace segments are dropped (nothing is made up)."""
    segs, info = model.transcribe(str(path), language=None if language in (None, "auto") else language, vad_filter=vad,
                                  beam_size=beam_size, condition_on_previous_text=False)
    cues = []
    for s in segs:                                   # generator: decoding happens here
        t = (s.text or "").strip()
        if t:
            cues.append({"text": t, "start": round(float(s.start), 2), "duration": round(max(float(s.end) - float(s.start), 0.5), 2)})
    return cues, info


def load_model(name, threads, compute_type, models_dir):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        sys.exit("faster-whisper is not installed. Optional: pip install faster-whisper   (not needed if you provide transcript files)")
    kw = {"device": "cpu", "compute_type": compute_type, "cpu_threads": threads}
    if models_dir:
        kw["download_root"] = models_dir
    return WhisperModel(name, **kw)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", default="base.en")
    ap.add_argument("--language", default="en", help="en (default) or 'auto' for multilingual models such as base/small")
    ap.add_argument("--compute-type", default="int8")
    ap.add_argument("--cpu-threads", type=int, default=4)
    ap.add_argument("--beam-size", type=int, default=1, help="1 = fastest; 5 = more accurate but slower")
    ap.add_argument("--no-vad", action="store_true", help="disable voice-activity filtering")
    ap.add_argument("--models-dir", default=None)
    ap.add_argument("--limit", type=int, default=0, help="max videos this run (0 = all)")
    ap.add_argument("--redo", action="store_true")
    a = ap.parse_args()
    reg = L.load_registry()
    todo = [(k, r) for k, r in sorted(reg.items()) if r.get("video_file") and Path(r["video_file"]).exists()
            and (a.redo or not (L.WORK / "transcripts" / f"{k}.json").exists())]
    if a.limit:
        todo = todo[: a.limit]
    if not todo:
        print("nothing to transcribe (no registered video files without a transcript).")
        return
    print(f"transcribing {len(todo)} video(s) with {a.model} on CPU ({a.cpu_threads} threads) ...")
    model = load_model(a.model, a.cpu_threads, a.compute_type, a.models_dir)
    log = []
    for k, r in todo:
        t0 = time.time()
        try:
            cues, info = transcribe_video(model, r["video_file"], a.language, not a.no_vad, a.beam_size)
            if not cues:
                raise ValueError("no speech detected")
            L.write_transcript(k, cues, f"asr_faster-whisper:{a.model}", {"language": getattr(info, "language", a.language), "machine_generated": True})
            if not r.get("duration_seconds") and getattr(info, "duration", None):
                r["duration_seconds"], r["duration_source"] = round(float(info.duration), 1), "asr_audio_duration"
            dur = float(r.get("duration_seconds") or 0)
            el = time.time() - t0
            log.append({"video_key": k, "status": "ok", "cue_count": len(cues), "seconds": round(el, 1),
                        "realtime_factor": round(el / dur, 2) if dur else "", "model": a.model, "at_utc": L.now()})
            print(f"  {k}: {len(cues)} cues in {el:.0f}s" + (f" ({el / dur:.2f}x video length)" if dur else ""))
        except Exception as e:
            log.append({"video_key": k, "status": f"error:{type(e).__name__}:{e}", "cue_count": 0, "seconds": round(time.time() - t0, 1),
                        "realtime_factor": "", "model": a.model, "at_utc": L.now()})
            print(f"  {k}: ERROR {type(e).__name__}: {e}")
        L.save_registry(reg)
        with open(L.WORK / "transcribe_log.csv", "a", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(log[-1].keys()))
            if f.tell() == 0:
                w.writeheader()
            w.writerow(log[-1])


if __name__ == "__main__":
    main()
