#!/usr/bin/env python3
"""OPTIONAL STEP 3 - Find loud moments (sudden audio peaks) in local video files to use as CANDIDATE windows.

    pip install av numpy
    python scripts\\audio_peaks.py --limit 5

Computes loudness per second, then picks windows around peaks that are far above the video's own typical level (robust z-score).
This is a SAMPLING AID only: loud can mean an explosion, music, a streamer screaming or just a volume change. It does not say a moment is good.
Output: work\\audio_peaks\\<video_key>.json (windows with start/end seconds, peak time, dB above median, z). Local processing only.
Needs numpy and PyAV (PyAV bundles FFmpeg libraries, so no separate FFmpeg install). Skip this step if you do not want it."""
import argparse, json, math, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wslib as L

SR = 16000


def per_second_db(path):
    import numpy as np
    import av
    c = av.open(str(path))
    if not c.streams.audio:
        raise ValueError("no audio stream")
    st = c.streams.audio[0]
    rs = av.AudioResampler(format="s16", layout="mono", rate=SR)
    sums, cnts, pos = np.zeros(4096), np.zeros(4096), 0

    def feed(x):
        nonlocal sums, cnts, pos
        n = len(x)
        if n == 0:
            return
        idx = (pos + np.arange(n)) // SR
        lo, hi = int(idx[0]), int(idx[-1])
        while hi + 1 > len(sums):
            sums, cnts = np.concatenate([sums, np.zeros(len(sums))]), np.concatenate([cnts, np.zeros(len(cnts))])
        sums[lo:hi + 1] += np.bincount(idx - lo, weights=x * x, minlength=hi - lo + 1)
        cnts[lo:hi + 1] += np.bincount(idx - lo, minlength=hi - lo + 1)
        pos += n

    for frame in c.decode(st):
        out = rs.resample(frame)
        for f in (out if isinstance(out, list) else [out]):
            if f is not None:
                feed(f.to_ndarray().reshape(-1).astype("float32") / 32768.0)
    out = rs.resample(None)
    for f in (out if isinstance(out, list) else ([out] if out is not None else [])):
        feed(f.to_ndarray().reshape(-1).astype("float32") / 32768.0)
    c.close()
    n_sec = int(pos // SR)
    if n_sec < 5:
        raise ValueError("audio shorter than 5 seconds")
    rms2 = sums[:n_sec] / np.maximum(cnts[:n_sec], 1)
    return (10 * np.log10(rms2 + 1e-10)).tolist()


def detect_windows(db, top=12, zmin=3.5, min_db_over=6.0, pre=12, post=18, min_len=15, smooth=3):
    """Pure function (no media access): per-second dB list -> candidate windows. Returns (windows, stats)."""
    n = len(db)
    sm = [sum(db[max(0, i - smooth // 2): i + smooth // 2 + 1]) / len(db[max(0, i - smooth // 2): i + smooth // 2 + 1]) for i in range(n)]
    srt = sorted(sm)
    med = srt[n // 2]
    mad = max(sorted(abs(x - med) for x in sm)[n // 2], 1.0)
    z = [0.6745 * (x - med) / mad for x in sm]
    peaks = [i for i in range(n) if z[i] >= zmin and sm[i] - med >= min_db_over and sm[i] >= max(sm[max(0, i - 4): i + 5])]
    peaks.sort(key=lambda i: -z[i])
    chosen = []
    for i in peaks:
        s, e = max(0, i - pre), min(n, i + post)
        if e - s < min_len:
            s = max(0, e - min_len)
        if e - s < min_len:
            continue
        if all(e <= c["start"] or s >= c["end"] for c in chosen):
            chosen.append({"start": float(s), "end": float(e), "peak_time": float(i), "db_over_median": round(sm[i] - med, 1), "z": round(z[i], 2)})
        if len(chosen) >= top:
            break
    return chosen, {"median_db": round(med, 1), "mad_db": round(mad, 2), "seconds": n}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--top", type=int, default=12)
    ap.add_argument("--zmin", type=float, default=3.5)
    ap.add_argument("--min-db-over", type=float, default=6.0)
    ap.add_argument("--pre", type=float, default=12)
    ap.add_argument("--post", type=float, default=18)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--redo", action="store_true")
    a = ap.parse_args()
    try:
        import numpy, av  # noqa
    except ImportError:
        sys.exit("This optional step needs:  pip install av numpy")
    reg = L.load_registry()
    out = L.WORK / "audio_peaks"
    out.mkdir(parents=True, exist_ok=True)
    todo = [(k, r) for k, r in sorted(reg.items()) if r.get("video_file") and Path(r["video_file"]).exists() and (a.redo or not (out / f"{k}.json").exists())]
    if a.limit:
        todo = todo[: a.limit]
    print(f"analyzing audio of {len(todo)} video(s) ...")
    for k, r in todo:
        try:
            db = per_second_db(r["video_file"])
            wins, stats = detect_windows(db, a.top, a.zmin, a.min_db_over, a.pre, a.post)
            (out / f"{k}.json").write_text(json.dumps({"video_key": k, "params": vars(a), "stats": stats, "windows": wins, "created_at_utc": L.now()}, indent=1), encoding="utf-8")
            if not r.get("duration_seconds"):
                r["duration_seconds"], r["duration_source"] = float(len(db)), "audio_stream_length"
            print(f"  {k}: {len(wins)} peak window(s)  (median {stats['median_db']} dB)")
        except Exception as e:
            print(f"  {k}: ERROR {type(e).__name__}: {e}")
    L.save_registry(reg)


if __name__ == "__main__":
    main()
