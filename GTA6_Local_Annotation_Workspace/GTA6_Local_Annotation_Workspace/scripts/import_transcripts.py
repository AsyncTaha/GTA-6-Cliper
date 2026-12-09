#!/usr/bin/env python3
"""STEP 2 - Import transcript files you provided (SRT, VTT, JSON list of {text,start,duration}, or TXT with [hh:mm:ss] lines).

    python scripts\\import_transcripts.py

Reads every registry row that has a transcript_file and writes work\\transcripts\\<video_key>.json plus a .meta.json recording
origin = user_provided. Nothing is invented: unparseable files are logged and skipped. If a video has no known duration, it is estimated from the
last caption (duration_source = transcript_last_cue_estimate) - correct it in the registry if you know the real length."""
import csv, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wslib as L


def main():
    reg = L.load_registry()
    if not reg:
        sys.exit("No registry found. Run scripts\\register_videos.py first.")
    log, ok = [], 0
    for key, r in sorted(reg.items()):
        tf = r.get("transcript_file")
        if not tf:
            continue
        try:
            cues = L.read_transcript_file(tf)
            if not cues:
                raise ValueError("no cues parsed")
            L.write_transcript(key, cues, "user_provided", {"source_file": Path(tf).name})
            if not r.get("duration_seconds"):
                last = cues[-1]
                r["duration_seconds"] = round(last["start"] + last["duration"], 1)
                r["duration_source"] = "transcript_last_cue_estimate"
            ok += 1
            log.append({"video_key": key, "status": "ok", "cue_count": len(cues), "file": Path(tf).name, "at_utc": L.now()})
        except Exception as e:
            log.append({"video_key": key, "status": f"error:{type(e).__name__}:{e}", "cue_count": 0, "file": Path(tf).name, "at_utc": L.now()})
    L.save_registry(reg)
    L.write_csv(L.WORK / "import_log.csv", log, ["video_key", "status", "cue_count", "file", "at_utc"])
    print(f"imported {ok} transcript(s); {len(log) - ok} problem(s) (see work\\import_log.csv)")


if __name__ == "__main__":
    main()
