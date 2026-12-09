"""Shared helpers for the local annotation workspace. Standard library only (optional extras are imported lazily by the scripts that need them)."""
import csv, hashlib, json, re
from datetime import datetime, timezone
from pathlib import Path

WS = Path(__file__).resolve().parent.parent                 # workspace root
WORK = WS / "work"
DEFAULT_CLEANED = WS.parent / "GTA6_Training_Data_Preparation" / "cleaned_video_dataset.csv"
DEFAULT_CHAPTERS = WS.parent / "GTA6_Segment_Intelligence_Dataset" / "segment_intelligence.csv"
VIDEO_EXT = {".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v", ".flv", ".ts"}
TRANSCRIPT_EXT = {".srt", ".vtt", ".json", ".txt"}
ID_RX = re.compile(r"(?<![A-Za-z0-9_-])([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])")
REG_FIELDS = ["video_key", "in_cleaned_dataset", "title", "creator_name", "duration_seconds", "duration_source", "video_file",
              "transcript_file", "source_url", "rights_note", "notes"]


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def hms(s):
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def read_csv(path):
    p = Path(path)
    if not p.exists():
        return []
    return list(csv.DictReader(open(p, encoding="utf-8-sig", newline="")))


def write_csv(path, rows, fields):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def load_cleaned(path=DEFAULT_CLEANED):
    """video_id -> row from the Stage 2 cleaned dataset (empty dict if the file is not present)."""
    return {r["video_id"]: r for r in read_csv(path)}


def load_registry(path=None):
    path = Path(path) if path else WORK / "video_registry.csv"
    return {r["video_key"]: r for r in read_csv(path)}


def save_registry(reg, path=None):
    path = Path(path) if path else WORK / "video_registry.csv"
    write_csv(path, [reg[k] for k in sorted(reg)], REG_FIELDS)


def local_key(stem):
    return "local_" + hashlib.sha1(stem.encode("utf-8")).hexdigest()[:8]


def detect_key(stem, known_ids):
    """11-char YouTube ID found in a file name (alone or inside [brackets]) and present in the dataset; otherwise a stable local_<hash> key."""
    for m in ID_RX.finditer(stem):
        if m.group(1) in known_ids:
            return m.group(1)
    return local_key(stem)


# ------------------------------------------------------------------ transcript parsing
def _sec(h, m, s, ms="0"):
    return int(h) * 3600 + int(m) * 60 + int(s) + int((ms + "000")[:3]) / 1000


TS = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})\s*-->\s*(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})")
TAGS = re.compile(r"<[^>]+>")
TXT = re.compile(r"^\s*\[?(?:(\d+):)?(\d{1,2}):(\d{2})\]?\s*[-:]?\s*(.+)$")


def parse_srt_vtt(text):
    cues, cur = [], None
    for line in text.replace("\r", "").split("\n"):
        m = TS.search(line)
        if m:
            if cur and cur["text"].strip():
                cues.append(cur)
            g = m.groups()
            cur = {"start": _sec(g[0] or 0, g[1], g[2], g[3]), "end": _sec(g[4] or 0, g[5], g[6], g[7]), "text": ""}
        elif cur is not None:
            if line.strip() == "" or line.strip().isdigit() or line.startswith(("WEBVTT", "NOTE", "Kind:", "Language:")):
                continue
            cur["text"] += " " + TAGS.sub("", line).strip()
    if cur and cur["text"].strip():
        cues.append(cur)
    out, prev = [], None
    for c in cues:                                    # collapse rolling auto-caption duplicates
        t = re.sub(r"\s+", " ", c["text"]).strip()
        if not t or t == prev:
            continue
        out.append({"text": t, "start": round(c["start"], 2), "duration": round(max(c["end"] - c["start"], 0.5), 2)})
        prev = t
    return out


def parse_txt(text):
    rows = []
    for line in text.splitlines():
        m = TXT.match(line)
        if m:
            rows.append((_sec(m.group(1) or 0, m.group(2), m.group(3)), m.group(4).strip()))
    out = []
    for i, (s, t) in enumerate(rows):
        e = rows[i + 1][0] if i + 1 < len(rows) else s + 5
        out.append({"text": t, "start": round(s, 2), "duration": round(max(e - s, 0.5), 2)})
    return out


def read_transcript_file(path):
    p = Path(path)
    raw = p.read_text(encoding="utf-8-sig", errors="replace")
    ext = p.suffix.lower()
    if ext == ".json":
        cues = [{"text": str(c["text"]), "start": float(c["start"]), "duration": float(c.get("duration", 2))} for c in json.loads(raw)]
    elif ext in (".srt", ".vtt"):
        cues = parse_srt_vtt(raw)
    else:
        cues = parse_txt(raw)
    cues.sort(key=lambda c: c["start"])
    return cues


def write_transcript(key, cues, origin, extra=None):
    d = WORK / "transcripts"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{key}.json").write_text(json.dumps(cues, ensure_ascii=False), encoding="utf-8")
    meta = {"video_key": key, "origin": origin, "cue_count": len(cues), "saved_at_utc": now()}
    meta.update(extra or {})
    (d / f"{key}.meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")


def transcript_origin(key):
    p = WORK / "transcripts" / f"{key}.meta.json"
    return json.loads(p.read_text(encoding="utf-8")).get("origin", "unknown") if p.exists() else "unknown"
