"""SYNTHETIC test fixtures (generated colour-pattern video, scripted subtitles, toy sheets). Never real GTA 6 data."""
import csv, json, shutil, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WS_REAL = HERE.parent
sys.path.insert(0, str(WS_REAL / "scripts"))
import wslib as L  # noqa: E402
import build_queue as BQ  # noqa: E402


def have_av():
    try:
        import av, PIL, numpy  # noqa
        return True
    except ImportError:
        return False


def make_video(path, seconds=90, fps=5, size=(160, 120)):
    """Synthetic moving colour pattern encoded with PyAV (no FFmpeg executable needed). Returns False if PyAV/numpy are missing."""
    try:
        import av
        import numpy as np
    except ImportError:
        return False
    c = av.open(str(path), "w")
    s = c.add_stream("mpeg4", rate=fps)
    s.width, s.height, s.pix_fmt = size[0], size[1], "yuv420p"
    for i in range(seconds * fps):
        img = np.zeros((size[1], size[0], 3), dtype="uint8")
        img[:, :, 0] = int((i / fps * 3) % 255)
        img[:, :, 1] = (i * 7) % 255
        img[: size[1] // 2, :, 2] = 200
        for p in s.encode(av.VideoFrame.from_ndarray(img, format="rgb24")):
            c.mux(p)
    for p in s.encode():
        c.mux(p)
    c.close()
    return True


def make_srt(path, seconds=88, step=4, inject=None):
    def ts(t):
        return f"{t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d},000"
    out = []
    for k in range(seconds // step):
        text = f"fixture line {k} okay so here we go"
        if inject and k == 2:
            text += " " + inject
        out.append(f"{k + 1}\n{ts(k * step)} --> {ts(k * step + step)}\n{text}\n")
    Path(path).write_text("\n".join(out), encoding="utf-8")


def read(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        return list(rd.fieldnames or []), [dict(r) for r in rd]


def write(path, header, rows):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=header, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def make_workspace(root, video, srt, key="local_fixture1"):
    root = Path(root)
    if root.exists():
        shutil.rmtree(root)
    shutil.copytree(WS_REAL / "scripts", root / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(WS_REAL / "config", root / "config")
    for d in ("work/batches", "work/transcripts", "work/annotations", "inputs/videos", "inputs/transcripts"):
        (root / d).mkdir(parents=True, exist_ok=True)
    cues = L.parse_srt_vtt(Path(srt).read_text(encoding="utf-8"))
    (root / "work" / "transcripts" / f"{key}.json").write_text(json.dumps(cues), encoding="utf-8")
    (root / "work" / "transcripts" / f"{key}.meta.json").write_text(json.dumps({"video_key": key, "origin": "user_provided"}), encoding="utf-8")
    reg = {k: "" for k in L.REG_FIELDS}
    reg.update(video_key=key, in_cleaned_dataset="false", title="Fixture video", creator_name="Fixture creator", duration_seconds="90", duration_source="fixture",
               video_file=str(video) if video else "", transcript_file=str(srt), source_url="")
    write(root / "work" / "video_registry.csv", L.REG_FIELDS, [reg])
    return root


def make_batch(path, n=6, key="local_fixture1", step=3, length=20):
    header = list(BQ.FIELDS)
    rows = []
    for i in range(n):
        s, e = i * step, i * step + length
        r = {c: "" for c in header}
        r.update(segment_id=f"{key}_{s:05d}_{e:05d}", source_video_id=key, source_video_title="Fixture video", creator_name="Fixture creator", start_seconds=str(s),
                 end_seconds=str(e), start_hms=L.hms(s), segment_duration_seconds=str(e - s), candidate_source="transcript_cue", cue_hits_sampling_aid_only="2",
                 transcript_origin="user_provided", transcript_excerpt="fixture excerpt")
        rows.append(r)
    write(path, header, rows)
    return header, rows
