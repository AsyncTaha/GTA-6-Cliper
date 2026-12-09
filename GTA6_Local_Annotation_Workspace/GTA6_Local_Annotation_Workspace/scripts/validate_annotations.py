#!/usr/bin/env python3
"""Validate filled annotation sheet(s) and produce the labeled segment dataset used by Stage 4 training.

    python scripts\validate_annotations.py --sheets work\batches\batch_001_alice.csv [work\batches\batch_001_bob.csv ...]

Videos are looked up in work\video_registry.csv (local videos and dataset-matched videos), with the Stage 2 cleaned dataset as a fallback.
Synthetic/sample rows (segment_id starting SAMPLE_ or SYN; annotator_id starting "test" or containing synth/sample/fake/dummy) are REJECTED so they can never reach training.

Outputs (in --out-dir)
  segment_intelligence_labeled.csv / .jsonl   valid rows only, one per segment (first annotator wins if several), Stage 3 column names
  annotation_errors.csv                        rejected rows with the reason(s) - fix them in the sheet and re-run
  annotation_report.md                         counts, agreement, circularity warning and Stage 4 readiness
Nothing is invented: blank judgment fields stay blank; rows that fail validation are never silently repaired.
Standard library only."""
import argparse, csv, json, math, re, sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wslib as WL

LABELS = ["Weak", "Moderate", "Strong", "Excellent"]
EVID = {"human_review", "frame_observation", "transcript_observation"}
HOOKS = {"immediate_action", "curiosity", "unexpected_event", "npc_behavior", "explosion", "crash", "police_chase", "funny_dialogue", "reaction", "suspense",
         "rare_discovery", "unusual_physics", "failure", "challenge", "other"}
CATS = {"funny_moments", "npc_chaos", "npc_reactions", "police_chases", "shootouts", "car_crashes", "vehicle_chaos", "unexpected_events", "glitches_and_bugs",
        "rare_discoveries", "easter_eggs", "hidden_secrets", "gameplay_fails", "rage_moments", "streamer_reactions", "insane_moments", "cinematic_moments",
        "roleplay", "exploration", "story_moments", "missions", "rare_encounters", "game_physics", "destruction", "experiments", "challenges",
        "comparison_content", "other"}
RATINGS = ["hook_strength", "surprise", "humor", "chaos", "action", "suspense", "emotional_reaction", "visual_interest", "audio_interest", "unpredictability",
           "replay_potential", "shareability", "story_clarity", "standalone_context", "retention_potential", "payoff_strength", "clip_completeness",
           "ending_quality", "event_intensity"]
BOOLS = ["understandable_without_full_video", "strong_beginning", "satisfying_payoff", "suitable_for_vertical", "requires_context", "subtitles_would_help",
         "has_dead_time", "suitable_for_15_60s_short", "has_natural_cut_point", "ending_encourages_replay"]
REQUIRED = ["hook_strength", "payoff_strength", "standalone_context", "clip_completeness"]
GATE = {"min_labeled_segments": 200, "min_source_videos": 30, "min_per_class": 15, "min_classes": 3}   # same thresholds as train_segment_ranker.py
try:
    _t = json.load(open(WL.WS / "config" / "targets.json", encoding="utf-8"))
    GATE = {k: _t[k] for k in GATE}
except Exception:
    pass
W = {"hook_strength": .18, "payoff_strength": .16, "standalone_context": .14, "clip_completeness": .10, "retention_potential": .10, "visual_interest": .08,
     "surprise": .06, "peak": .10, "replay_potential": .04, "audio_interest": .04}


def num(v):
    try:
        return float(str(v).strip())
    except ValueError:
        return None


def tobool(v):
    s = str(v).strip().lower()
    return True if s in ("true", "1", "yes", "y") else False if s in ("false", "0", "no", "n") else None


def rubric(r):
    parts, ws = 0.0, 0.0
    for k, w in W.items():
        if k == "peak":
            vals = [r[c] for c in ("humor", "chaos", "action", "suspense", "emotional_reaction") if r.get(c) is not None]
            v = max(vals) if vals else None
        else:
            v = r.get(k)
        if v is not None:
            parts += w * v
            ws += w
    if not ws:
        return None, None
    s = 10 * parts / ws
    lvl = 3 if s >= 80 else 2 if s >= 65 else 1 if s >= 45 else 0
    if lvl == 3 and not (r["hook_strength"] >= 7 and r["payoff_strength"] >= 7 and r["standalone_context"] >= 7): lvl = 2
    if lvl == 2 and not (r["hook_strength"] >= 6 and (r["payoff_strength"] >= 6 or r["standalone_context"] >= 6)): lvl = 1
    if r.get("requires_context") is True and r["standalone_context"] < 5 and lvl > 0: lvl -= 1
    if r["clip_completeness"] < 4 or r.get("has_dead_time") is True: lvl = 0
    return round(s, 2), LABELS[lvl]


def qwk(a, b, k=4):
    n = len(a)
    if n < 2:
        return None
    O = [[0] * k for _ in range(k)]
    for x, y in zip(a, b):
        O[x][y] += 1
    ha, hb = [sum(r) for r in O], [sum(O[i][j] for i in range(k)) for j in range(k)]
    num_, den = 0.0, 0.0
    for i in range(k):
        for j in range(k):
            w = (i - j) ** 2 / (k - 1) ** 2
            num_ += w * O[i][j]
            den += w * ha[i] * hb[j] / n
    return None if den == 0 else round(1 - num_ / den, 3)


def spearman(x, y):
    def rank(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2 + 1
            i = j + 1
        return r
    if len(x) < 3:
        return None
    rx, ry = rank(x), rank(y)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    sx = math.sqrt(sum((a - mx) ** 2 for a in rx)); sy = math.sqrt(sum((b - my) ** 2 for b in ry))
    return None if sx == 0 or sy == 0 else round(sum((a - mx) * (b - my) for a, b in zip(rx, ry)) / (sx * sy), 3)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sheets", nargs="+", required=True)
    ap.add_argument("--registry", default=str(WL.WORK / "video_registry.csv"))
    ap.add_argument("--videos", default=str(WL.DEFAULT_CLEANED), help="fallback: Stage 2 cleaned dataset")
    ap.add_argument("--allow-synthetic-for-testing", action="store_true", help="TEST HARNESS ONLY: accept synthetic markers and stamp the output as not for training")
    ap.add_argument("--out-dir", default=str(WL.WORK / "labeled_output"))
    a = ap.parse_args()
    vids = {k: {"title": v["title"], "channel_title": v["channel_title"], "duration_seconds": v["duration_seconds"], "source_url": v["video_url"]}
            for k, v in WL.load_cleaned(a.videos).items()}
    for k, v in WL.load_registry(a.registry).items():
        vids[k] = {"title": v["title"], "channel_title": v["creator_name"], "duration_seconds": v["duration_seconds"], "source_url": v["source_url"], "video_file": v["video_file"]}
    SYN = ("sample_", "syn")
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    good, errors, seen = [], [], {}
    per_annot = defaultdict(dict)
    n_rows = 0
    for sheet in a.sheets:
        for ln, r in enumerate(csv.DictReader(open(sheet, encoding="utf-8-sig")), start=2):
            n_rows += 1
            errs, warns = [], []
            label_raw = (r.get("clip_quality_label") or "").strip().capitalize()
            if not label_raw and not any((r.get(k) or "").strip() for k in RATINGS):
                continue                                      # untouched row: not an error
            sid, vid = (r.get("segment_id") or "").strip(), (r.get("source_video_id") or "").strip()
            if vid not in vids:
                errs.append("unknown source_video_id (not in video registry)")
            ann_l = (r.get("annotator_id") or "").strip().lower()
            if not a.allow_synthetic_for_testing and (sid.lower().startswith(("sample_", "syn")) or ann_l.startswith("test") or any(t in ann_l for t in ("synth", "sample", "fake", "dummy"))):
                errs.append("synthetic/sample/test marker in segment_id or annotator_id: rejected so it cannot reach training")
            s0, e0 = num(r.get("start_seconds")), num(r.get("end_seconds"))
            s = num(r.get("adjust_start_seconds")) if (r.get("adjust_start_seconds") or "").strip() else s0
            e = num(r.get("adjust_end_seconds")) if (r.get("adjust_end_seconds") or "").strip() else e0
            if s is None or e is None or e <= s or s < 0:
                errs.append("invalid start/end seconds")
            else:
                d = float(vids.get(vid, {}).get("duration_seconds") or 0)
                if d and e > d + 1:
                    errs.append("end beyond source video duration")
                if e - s < 5: errs.append("segment shorter than 5 s")
                if e - s > 180: warns.append("longer than 180 s (not clip-sized)")
            ann = (r.get("annotator_id") or "").strip()
            if not ann:
                errs.append("annotator_id missing")
            ev = (r.get("evidence_type_used") or "").strip()
            if label_raw != "Unclassified" and ev not in EVID:
                errs.append(f"evidence_type_used must be one of {sorted(EVID)}")
            if label_raw not in LABELS + ["Unclassified"]:
                errs.append("clip_quality_label must be Excellent/Strong/Moderate/Weak/Unclassified")
            vals = {}
            for k in RATINGS:
                raw = (r.get(k) or "").strip()
                if raw:
                    v = num(raw)
                    if v is None or not 0 <= v <= 10:
                        errs.append(f"{k} must be a number 0-10")
                    else:
                        vals[k] = v
            for k in BOOLS:
                raw = (r.get(k) or "").strip()
                if raw:
                    b = tobool(raw)
                    if b is None:
                        errs.append(f"{k} must be true/false")
                    else:
                        vals[k] = b
            if label_raw in LABELS:
                miss = [k for k in REQUIRED if k not in vals]
                if miss:
                    errs.append("graded label needs required ratings: " + ",".join(miss))
                conf = num(r.get("label_confidence"))
                if conf is None or not 0 <= conf <= 1:
                    errs.append("label_confidence must be 0-1 for graded rows")
                if label_raw == "Excellent" and ev == "transcript_observation":
                    errs.append("Excellent requires human_review or frame_observation evidence")
            ht = (r.get("hook_type") or "").strip().lower()
            if ht and ht not in HOOKS:
                errs.append("unknown hook_type")
            cats = [c.strip() for c in (r.get("event_category") or "").replace(";", "|").split("|") if c.strip()]
            if any(c not in CATS for c in cats):
                errs.append("unknown event_category slug")
            key = (sid, ann)
            if key in seen:
                errs.append("duplicate segment_id for the same annotator")
            seen[key] = True
            if errs:
                errors.append({"sheet": Path(sheet).name, "line": ln, "segment_id": sid, "errors": "; ".join(errs)})
                continue
            rec = {"segment_id": sid, "source_video_id": vid,
                   "source_video_url": (vids[vid]["source_url"] + f"&t={int(s)}s") if "youtube.com/watch" in (vids[vid].get("source_url") or "") else None, "source_video_title": vids[vid]["title"],
                   "creator_name": vids[vid]["channel_title"], "start_seconds": s, "end_seconds": e, "segment_duration_seconds": round(e - s, 2),
                   "evidence_type": ev, "evidence_confidence": num(r.get("label_confidence")), "clip_quality_classification": label_raw,
                   "classification_confidence": num(r.get("label_confidence")), "hook_type": ht or None, "time_to_hook_seconds": num(r.get("time_to_hook_seconds")),
                   "event_category": "|".join(cats) or None, "main_event": (r.get("main_event") or "").strip() or None,
                   "event_description": (r.get("event_description") or "").strip() or None, "setup": (r.get("setup") or "").strip() or None,
                   "payoff": (r.get("payoff") or "").strip() or None, "annotator_id": ann, "annotation_date": (r.get("annotation_date") or "").strip() or None,
                   "label_basis": "human_annotation", "candidate_source": r.get("candidate_source"), "transcript_origin": (r.get("transcript_origin") or "").strip() or None, "video_file": vids[vid].get("video_file") or None, "validation_warnings": "; ".join(warns) or None}
            rec.update({k: vals.get(k) for k in RATINGS + BOOLS})
            if label_raw in LABELS:
                sc, lb = rubric({**vals})
                rec["rubric_reference_score"], rec["rubric_reference_label"] = sc, lb
            per_annot[sid][ann] = rec
            if sid not in {g["segment_id"] for g in good}:
                good.append(rec)
    # overlap warnings (same video, overlapping ranges)
    byv = defaultdict(list)
    for g in good:
        byv[g["source_video_id"]].append(g)
    n_overlap = 0
    for rs in byv.values():
        rs.sort(key=lambda g: g["start_seconds"])
        for x, y in zip(rs, rs[1:]):
            if y["start_seconds"] < x["end_seconds"]:
                n_overlap += 1
                for g in (x, y):
                    g["validation_warnings"] = ((g["validation_warnings"] or "") + "; overlaps another segment").strip("; ")
    cols = list(good[0].keys()) if good else ["segment_id"]
    with open(out / "segment_intelligence_labeled.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(good)
    with open(out / "segment_intelligence_labeled.jsonl", "w", encoding="utf-8") as f:
        for g in good:
            f.write(json.dumps(g, ensure_ascii=False) + "\n")
    with open(out / "annotation_errors.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["sheet", "line", "segment_id", "errors"])
        w.writeheader()
        w.writerows(errors)
    # ---- report
    graded = [g for g in good if g["clip_quality_classification"] in LABELS and g["evidence_type"] in EVID]
    cls = Counter(g["clip_quality_classification"] for g in graded)
    nv = len({g["source_video_id"] for g in graded})
    agree = []
    for sid_, d_ in per_annot.items():
        ks = sorted(d_)
        if len(ks) >= 2:
            agree.append((d_[ks[0]], d_[ks[1]]))
    ag = None
    if agree:
        la = [LABELS.index(p["clip_quality_classification"]) for p, q in agree if p["clip_quality_classification"] in LABELS and q["clip_quality_classification"] in LABELS]
        lb = [LABELS.index(q["clip_quality_classification"]) for p, q in agree if p["clip_quality_classification"] in LABELS and q["clip_quality_classification"] in LABELS]
        ag = {"double_annotated_segments": len(la), "exact_agreement": round(sum(x == y for x, y in zip(la, lb)) / len(la), 3) if la else None, "quadratic_weighted_kappa": qwk(la, lb) if la else None}
    rs = [(g["rubric_reference_score"], LABELS.index(g["clip_quality_classification"])) for g in graded if g.get("rubric_reference_score") is not None]
    match = sum(g["rubric_reference_label"] == g["clip_quality_classification"] for g in graded) / len(graded) if graded else None
    circ = bool(match is not None and match >= 0.95 and len(graded) >= 20)
    short = []
    if len(graded) < GATE["min_labeled_segments"]: short.append(f"need {GATE['min_labeled_segments'] - len(graded)} more graded segments")
    if nv < GATE["min_source_videos"]: short.append(f"need {GATE['min_source_videos'] - nv} more source videos")
    if len(cls) < GATE["min_classes"]: short.append(f"need at least {GATE['min_classes']} classes present")
    for k in LABELS:
        if 0 < cls.get(k, 0) < GATE["min_per_class"] or (cls.get(k, 0) == 0 and len(cls) >= 1 and k in ("Weak", "Moderate", "Strong")):
            short.append(f"class {k}: {cls.get(k, 0)} < {GATE['min_per_class']}")
    rep = f"""# Annotation validation report

- Rows read: {n_rows} | valid rows written: {len(good)} | rejected (see annotation_errors.csv): {len(errors)} | untouched rows ignored
- Graded segments usable for training (Weak..Excellent with E1-E3 evidence): **{len(graded)}** from **{nv}** source videos
- Class counts: {dict(cls)}
- Overlapping segment pairs (warning only): {n_overlap}
- Evidence types: {dict(Counter(g['evidence_type'] for g in graded))}
- Annotators: {dict(Counter(g['annotator_id'] for g in good))}
- Double-annotated agreement: {ag if ag else 'none (no segment annotated by two people) - get a second annotator on >= 10% of rows'}
- Rubric-vs-label: exact match {round(match, 3) if match is not None else 'n/a'}; Spearman {spearman([x for x, _ in rs], [y for _, y in rs]) if rs else 'n/a'}
- **Circularity warning:** {'YES - labels reproduce the rubric formula almost exactly. If you derived labels from the ratings, a model trained on these ratings only learns your formula. Give holistic label judgments independent of the ratings.' if circ else 'no'}

## Stage 4 readiness (thresholds in train_segment_ranker.py)
{'READY: thresholds met. Run train_segment_ranker.py on segment_intelligence_labeled.csv.' if not short else 'NOT READY: ' + '; '.join(short)}
"""
    if a.allow_synthetic_for_testing:
        (out / "SYNTHETIC_TEST_OUTPUT_DO_NOT_TRAIN.txt").write_text("Produced with --allow-synthetic-for-testing. Not real data; never train on it.\n", encoding="utf-8")
    (out / "annotation_report.md").write_text(rep, encoding="utf-8")
    print(rep)


if __name__ == "__main__":
    main()
