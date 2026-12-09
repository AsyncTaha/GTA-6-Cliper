#!/usr/bin/env python3
"""Extract a few representative still frames around each candidate (no AI involved). Frames go to work\\frames\\<segment_id>\\.

    python scripts\\extract_candidate_frames.py --batch work\\batches\\batch_001.csv --video "C:\\videos\\clip.mp4" --limit 5

Backends tried in this order (use --frame-backend to force one): PyAV+Pillow (pip install av pillow), ffmpeg on PATH, OpenCV (pip install opencv-python).
If none is installed the script says so and exits without writing anything. One frame is held in memory at a time; frames are resized (default 448 px wide)."""
import argparse, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wslib as L
import preann_lib as P


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--batch", required=True)
    ap.add_argument("--video", default=None)
    ap.add_argument("--key", default=None)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--offset", type=int, default=0)
    ap.add_argument("--frames", type=int, default=None)
    ap.add_argument("--frame-backend", default="auto", choices=["auto", "av", "ffmpeg", "opencv"])
    ap.add_argument("--policy", default=None)
    a = ap.parse_args()
    a.transcript = None
    pol = P.load_policy(a.policy)
    try:
        backend = P.pick_backend(a.frame_backend)
    except P.FrameError as e:
        sys.exit(f"error: {e}")
    if backend is None:
        sys.exit("No frame backend available. Install one (minimum: pip install av pillow) or put ffmpeg on PATH. Nothing was written.")
    header, rows = P.read_sheet(a.batch)
    miss = P.check_schema(header)
    if miss:
        sys.exit("not an annotation sheet; missing columns: " + ", ".join(miss[:6]))
    ctx = P.Ctx(a, pol, P.NoneProvider(), backend, L.load_registry(), "frames_only")
    n = 0
    for r in rows[a.offset:]:
        if a.limit and n >= a.limit:
            break
        key, reg, vpath, _, dur = P._resolve(r, ctx)
        if not vpath or not Path(vpath).exists():
            print(f"  {r['segment_id']}: video file not found (give --video or fill the registry)")
            continue
        cnt = a.frames if a.frames is not None else pol["frames"]["count"]
        times = P.frame_times(float(r["start_seconds"]), float(r["end_seconds"]), cnt)
        out = L.WORK / "frames" / r["segment_id"]
        out.mkdir(parents=True, exist_ok=True)
        got = backend.extract(vpath, times, out, pol["frames"]["width"], pol["frames"]["jpeg_quality"])
        print(f"  {r['segment_id']}: {len(got)}/{len(times)} frame(s) -> {out}")
        n += 1
    print(f"done ({backend.name}); processed {n} candidate(s)")


if __name__ == "__main__":
    main()
