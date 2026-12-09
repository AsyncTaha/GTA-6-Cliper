#!/usr/bin/env python3
"""STEP 1 - Register your local video and transcript files.

    python scripts\\register_videos.py

Scans inputs\\videos and inputs\\transcripts (including subfolders) and writes work\\video_registry.csv, one row per video.
- A file whose name contains an 11-character YouTube ID that exists in the Stage 2 cleaned dataset is linked to that dataset row (title, creator,
  duration, URL come from the dataset). Anything else becomes a local video with key local_<hash>; fill title/creator in the registry yourself.
- Duration is read from the video file if PyAV or ffprobe is available; otherwise it stays blank (the transcript import estimates it from the last
  caption). You can always type it into the registry.
- Re-running is safe: values you already edited in the registry are kept.
Nothing is downloaded and no network is used. Only register videos/transcripts you have the right to analyze."""
import argparse, shutil, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wslib as L


def video_duration(path):
    try:
        import av
        with av.open(str(path)) as c:
            if c.duration:
                return round(c.duration / 1_000_000, 1), "video_file_pyav"
    except Exception:
        pass
    if shutil.which("ffprobe"):
        try:
            out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
                                 capture_output=True, text=True, timeout=60).stdout.strip()
            if out:
                return round(float(out), 1), "video_file_ffprobe"
        except Exception:
            pass
    return None, ""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--videos-dir", default=str(L.WS / "inputs" / "videos"))
    ap.add_argument("--transcripts-dir", default=str(L.WS / "inputs" / "transcripts"))
    ap.add_argument("--cleaned", default=str(L.DEFAULT_CLEANED))
    a = ap.parse_args()
    known = L.load_cleaned(a.cleaned)
    if not known:
        print("note: Stage 2 cleaned dataset not found/empty; every video will be registered as a local video.")
    reg = L.load_registry()
    seen = set()
    vids = [p for p in Path(a.videos_dir).rglob("*") if p.is_file() and p.suffix.lower() in L.VIDEO_EXT]
    trs = [p for p in Path(a.transcripts_dir).rglob("*") if p.is_file() and p.suffix.lower() in L.TRANSCRIPT_EXT
           and not p.name.startswith("PUT_")]
    for kind, files in (("video", vids), ("transcript", trs)):
        for p in sorted(files):
            key = L.detect_key(p.stem, known)
            row = reg.get(key) or {k: "" for k in L.REG_FIELDS}
            row["video_key"] = key
            row["in_cleaned_dataset"] = "true" if key in known else "false"
            if key in known:
                d = known[key]
                for f, v in (("title", d["title"]), ("creator_name", d["channel_title"]), ("duration_seconds", d["duration_seconds"]),
                             ("source_url", d["video_url"])):
                    if not row.get(f):
                        row[f] = v
                if not row.get("duration_source"):
                    row["duration_source"] = "cleaned_dataset"
            elif not row.get("title"):
                row["title"] = p.stem
            if kind == "video":
                row["video_file"] = str(p)
                if not row.get("duration_seconds"):
                    dur, src = video_duration(p)
                    if dur:
                        row["duration_seconds"], row["duration_source"] = dur, src
            else:
                row["transcript_file"] = str(p)
            reg[key] = row
            seen.add(key)
    L.save_registry(reg)
    n_v = sum(1 for r in reg.values() if r["video_file"])
    n_t = sum(1 for r in reg.values() if r["transcript_file"])
    n_d = sum(1 for r in reg.values() if r["in_cleaned_dataset"] == "true")
    nodur = [k for k, r in reg.items() if not r["duration_seconds"]]
    print(f"registry: {len(reg)} video(s) | with video file: {n_v} | with transcript file: {n_t} | matched to dataset: {n_d} | local-only: {len(reg) - n_d}")
    if nodur:
        print(f"  {len(nodur)} video(s) have no duration yet (fine if they have a transcript; otherwise enter duration_seconds in the registry)")
    print(f"  -> {L.WORK / 'video_registry.csv'}")
    if not reg:
        print("  nothing found. Put files into inputs\\videos and/or inputs\\transcripts and run again.")


if __name__ == "__main__":
    main()
