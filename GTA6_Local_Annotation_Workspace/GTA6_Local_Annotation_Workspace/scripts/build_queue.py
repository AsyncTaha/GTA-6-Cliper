#!/usr/bin/env python3
"""STEP 4 - Build the ANNOTATION QUEUE of candidate moments for a human to watch and label.

    python scripts\\build_queue.py --per-video 8 --control-fraction 0.25 --batch-size 40

Candidate sources (all optional; whatever exists is used):
  manual_mark              moments YOU list in inputs\\manual_marks\\manual_marks.csv (video_key,start_seconds,end_seconds,note)
  creator_chapter          real creator chapter timestamps from the Stage 3 dataset, for videos you have registered (5-180 s chapters)
  transcript_cue           windows (15-60 s) built from caption timestamps that contain lexical cues ("no way", "explosion", ...)
  audio_peak               loud-moment windows from scripts\\audio_peaks.py
  control_low_signal       RANDOM low-cue windows (no cues, no loud peak) so Weak/Moderate examples exist and a model cannot learn "cue = good"
Cue words, loudness and chapter titles are SAMPLING AIDS. They are not labels and not evidence that a moment is good or even what it contains.
All judgment columns stay blank. Output:  work\\annotation_sheet_master.csv  and  work\\batches\\batch_001.csv ...  (open in Excel, UTF-8)."""
import argparse, csv, hashlib, json, math, random, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wslib as L

CUE = re.compile(r"what the|no way|oh my god|\bomg\b|did that just|holy|what was that|unexpected|suddenly|how did|what is happening|are you kidding|"
                 r"\blol\b|haha|laugh|i'?m dead|explo|crash|chaos|shooting|\bcops?\b|police|wanted|blow up|helicopter|\btank\b|on fire|"
                 r"scream|yell|oh no|no no no|get out|run\b", re.I)
RATINGS = ["surprise", "humor", "chaos", "action", "suspense", "emotional_reaction", "visual_interest", "audio_interest", "unpredictability",
           "replay_potential", "shareability", "story_clarity", "standalone_context", "retention_potential", "payoff_strength", "clip_completeness",
           "ending_quality", "event_intensity"]
BOOLS = ["understandable_without_full_video", "strong_beginning", "satisfying_payoff", "suitable_for_vertical", "requires_context",
         "subtitles_would_help", "has_dead_time", "suitable_for_15_60s_short", "has_natural_cut_point", "ending_encourages_replay"]
PREFILLED = ["segment_id", "source_video_id", "source_video_title", "creator_name", "source_video_url", "video_file", "start_seconds", "end_seconds",
             "start_hms", "segment_duration_seconds", "candidate_source", "cue_hits_sampling_aid_only", "audio_peak_z_sampling_aid_only",
             "transcript_origin", "transcript_excerpt", "creator_chapter_title", "manual_note"]
ANNOTATE = ["annotator_id", "annotation_date", "evidence_type_used", "clip_quality_label", "label_confidence", "adjust_start_seconds", "adjust_end_seconds",
            "main_event", "event_description", "setup", "payoff", "event_category", "hook_type", "hook_strength", "time_to_hook_seconds"] + RATINGS + BOOLS + ["notes"]
FIELDS = PREFILLED + ANNOTATE
PRIORITY = {"manual_mark": 0, "creator_chapter": 1, "transcript_cue": 2, "audio_peak": 3}


def cue_windows(cues, lo, hi, target):
    out, last = [], -999
    for i, c in enumerate(cues):
        if c["start"] - last < 8:
            continue
        s, j, text = c["start"], i, []
        e = s
        while j < len(cues) and cues[j]["start"] - s < hi:
            text.append(cues[j]["text"])
            e = cues[j]["start"] + cues[j]["duration"]
            j += 1
            if e - s >= target:
                break
        e = min(e, s + hi)
        if e - s >= lo:
            t = " ".join(text)
            out.append({"start": s, "end": e, "text": t, "hits": len(CUE.findall(t)), "words": len(t.split())})
            last = s
    return out


def overlaps(a, b):
    return not (a["end"] <= b["start"] or a["start"] >= b["end"])


def overlap_frac(w, o):
    return max(0.0, min(w["end"], o["end"]) - max(w["start"], o["start"])) / max(w["end"] - w["start"], 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--per-video", type=int, default=8, help="max NON-control candidates per video")
    ap.add_argument("--control-fraction", type=float, default=0.25, help="share of rows that are low-signal controls")
    ap.add_argument("--min-len", type=float, default=15)
    ap.add_argument("--max-len", type=float, default=60)
    ap.add_argument("--target-len", type=float, default=30)
    ap.add_argument("--min-hits", type=int, default=2)
    ap.add_argument("--max-total", type=int, default=0, help="cap on total rows (0 = no cap); videos are sampled round-robin so many videos stay represented")
    ap.add_argument("--batch-size", type=int, default=40)
    ap.add_argument("--marks", default=str(L.WS / "inputs" / "manual_marks" / "manual_marks.csv"))
    ap.add_argument("--chapters", default=str(L.DEFAULT_CHAPTERS))
    ap.add_argument("--no-chapters", action="store_true")
    ap.add_argument("--blind-controls", action="store_true",
                    help="also create random control windows for videos that have NO transcript/peaks (needs known duration; content is unknown)")
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    reg = L.load_registry()
    if not reg:
        sys.exit("No registry. Run scripts\\register_videos.py first.")
    marks = {}
    for r in L.read_csv(a.marks):
        marks.setdefault(r["video_key"], []).append(r)
    chap = {}
    if not a.no_chapters:
        for r in L.read_csv(a.chapters):
            chap.setdefault(r["source_video_id"], []).append(r)
    rows, per_video_n, skipped = [], {}, []
    for key, r in sorted(reg.items()):
        dur = float(r["duration_seconds"]) if r.get("duration_seconds") else 0.0
        tr_path, pk_path = L.WORK / "transcripts" / f"{key}.json", L.WORK / "audio_peaks" / f"{key}.json"
        cues = json.loads(tr_path.read_text(encoding="utf-8")) if tr_path.exists() else []
        peaks = json.loads(pk_path.read_text(encoding="utf-8"))["windows"] if pk_path.exists() else []
        origin = L.transcript_origin(key) if cues else ""
        cands = []
        for m in marks.get(key, []):
            try:
                cands.append({"start": float(m["start_seconds"]), "end": float(m["end_seconds"]), "src": "manual_mark", "strength": 99, "note": m.get("note", "")})
            except (ValueError, KeyError):
                skipped.append((key, "bad manual mark row"))
        for c in chap.get(key, []):
            d = float(c["segment_duration_seconds"])
            if 5 <= d <= 180:
                cands.append({"start": float(c["start_seconds"]), "end": float(c["end_seconds"]), "src": "creator_chapter", "strength": 50, "chapter": c["main_event"]})
        cw = [w for w in cue_windows(cues, a.min_len, a.max_len, a.target_len) if not dur or w["end"] <= dur + 1] if cues else []
        for w in cw:
            zs = [p["z"] for p in peaks if overlaps(w, p)]
            w["peak_z"] = max(zs) if zs else None
        for w in cw:
            if w["hits"] >= a.min_hits:
                cands.append({"start": w["start"], "end": w["end"], "src": "transcript_cue", "strength": w["hits"] + 0.5 * (w["peak_z"] or 0), "hits": w["hits"],
                              "peak_z": w["peak_z"], "text": w["text"]})
        for p in peaks:
            hits = [w for w in cw if overlaps(p, w)]
            cands.append({"start": p["start"], "end": p["end"], "src": "audio_peak", "strength": p["z"] + (0.5 * max([w["hits"] for w in hits]) if hits else 0),
                          "peak_z": p["z"], "hits": max([w["hits"] for w in hits]) if hits else None, "text": " ".join(w["text"] for w in hits)[:500]})
        cands.sort(key=lambda c: (PRIORITY[c["src"]], -c["strength"], c["start"]))
        chosen = []
        for c in cands:
            if len(chosen) >= a.per_video:
                break
            if c["end"] - c["start"] >= 5 and all(not overlaps(c, o) for o in chosen):
                chosen.append(c)
        n_ctrl = int(round(len(chosen) * a.control_fraction / max(1e-9, 1 - a.control_fraction))) if chosen else (2 if a.blind_controls and dur else 0)
        rng = random.Random(int(hashlib.md5((key + str(a.seed)).encode()).hexdigest()[:8], 16))
        ctrl = []
        pool = [w for w in cw if w["hits"] == 0 and w["words"] >= 25 and w["peak_z"] is None]
        rng.shuffle(pool)
        for w in pool:
            if len(ctrl) < n_ctrl and all(not overlaps(w, o) for o in chosen + ctrl):
                ctrl.append({"start": w["start"], "end": w["end"], "src": "control_low_signal", "hits": 0, "peak_z": None, "text": w["text"]})
        if not cw and (peaks or a.blind_controls) and dur >= 60 and len(ctrl) < n_ctrl:
            for _ in range(60):
                s = rng.uniform(0, dur - a.target_len)
                w = {"start": float(int(s)), "end": float(int(s + a.target_len))}
                if len(ctrl) < n_ctrl and all(not overlaps(w, o) for o in chosen + ctrl) and not any(overlaps(w, p) for p in peaks):
                    ctrl.append({"start": w["start"], "end": w["end"], "src": "control_low_signal", "hits": None, "peak_z": None, "text": ""})
        if not chosen and not ctrl:
            skipped.append((key, "no candidate source (add a transcript, run audio_peaks, add manual marks, or use --blind-controls)"))
            continue
        per_video_n[key] = len(chosen) + len(ctrl)
        for rank, c in enumerate(chosen + ctrl):
            rows.append((key, rank, c))
    if a.max_total and len(rows) > a.max_total:                      # round-robin across videos
        byv = {}
        for key, rank, c in rows:
            byv.setdefault(key, []).append((key, rank, c))
        picked, i = [], 0
        while len(picked) < a.max_total and any(i < len(v) for v in byv.values()):
            for v in byv.values():
                if i < len(v) and len(picked) < a.max_total:
                    picked.append(v[i])
            i += 1
        rows = picked
    out = []
    for key, rank, c in rows:
        r = reg[key]
        st, en = int(c["start"]), int(round(c["end"]))
        url = f"{r['source_url']}&t={st}s" if r.get("source_url") and "youtube.com/watch" in r["source_url"] else ""
        row = {k: "" for k in FIELDS}
        row.update(segment_id=f"{key}_{st:05d}_{en:05d}", source_video_id=key, source_video_title=r["title"], creator_name=r["creator_name"],
                   source_video_url=url, video_file=r["video_file"], start_seconds=st, end_seconds=en, start_hms=L.hms(st), segment_duration_seconds=en - st,
                   candidate_source=c["src"], cue_hits_sampling_aid_only="" if c.get("hits") is None else c["hits"],
                   audio_peak_z_sampling_aid_only="" if c.get("peak_z") is None else c["peak_z"],
                   transcript_origin=L.transcript_origin(key) if c.get("text") else "", transcript_excerpt=(c.get("text") or "")[:500],
                   creator_chapter_title=c.get("chapter", ""), manual_note=c.get("note", ""))
        out.append(row)
    out.sort(key=lambda r: hashlib.md5(r["segment_id"].encode()).hexdigest())     # stable shuffle
    L.write_csv(L.WORK / "annotation_sheet_master.csv", out, FIELDS)
    bdir = L.WORK / "batches"
    bdir.mkdir(exist_ok=True)
    for old in bdir.glob("batch_*.csv"):          # only regenerate the untouched numbered batches; never delete files you named/filled (batch_001_alice.csv etc.)
        if re.fullmatch(r"batch_\d{3}\.csv", old.name):
            old.unlink()
    for i in range(0, len(out), a.batch_size):
        L.write_csv(bdir / f"batch_{i // a.batch_size + 1:03d}.csv", out[i:i + a.batch_size], FIELDS)
    from collections import Counter
    src = Counter(r["candidate_source"] for r in out)
    print(f"queue: {len(out)} candidate row(s) from {len({r['source_video_id'] for r in out})} video(s) | sources: {dict(src)}")
    print(f"  master: {L.WORK / 'annotation_sheet_master.csv'} | batches of {a.batch_size}: {L.WORK / 'batches'} ({(len(out) + a.batch_size - 1) // a.batch_size} file(s))")
    for key, why in skipped:
        print(f"  skipped {key}: {why}")
    if len({r['source_video_id'] for r in out}) < 30:
        print("  NOTE: fewer than 30 videos in the queue; Stage 4 needs 30+ source videos.")


if __name__ == "__main__":
    main()
