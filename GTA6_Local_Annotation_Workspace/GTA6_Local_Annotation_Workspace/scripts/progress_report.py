#!/usr/bin/env python3
"""STEP 7 - Progress report. Counts ONLY what exists in work\\ right now; never estimates or assumes work was done.

    python scripts\\progress_report.py        ->  prints it and writes PROGRESS_REPORT.md in the workspace root"""
import json, re, sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wslib as L

EVID = {"human_review", "frame_observation", "transcript_observation"}
LABELS = ["Weak", "Moderate", "Strong", "Excellent"]


def main():
    T = json.load(open(L.WS / "config" / "targets.json", encoding="utf-8"))
    reg = L.load_registry()
    tdir, pdir = L.WORK / "transcripts", L.WORK / "audio_peaks"
    origins = Counter(L.transcript_origin(p.stem) for p in tdir.glob("*.json") if not p.name.endswith(".meta.json")) if tdir.exists() else Counter()
    n_peaks = len(list(pdir.glob("*.json"))) if pdir.exists() else 0
    master = L.read_csv(L.WORK / "annotation_sheet_master.csv")
    batches = sorted(list((L.WORK / "batches").glob("*.csv")) + list((L.WORK / "annotations").glob("*.csv"))) if (L.WORK / "batches").exists() or (L.WORK / "annotations").exists() else []
    batches = [b for b in batches if not re.fullmatch(r"batch_\d{3}\.csv", b.name)]      # untouched generated batches are not annotation work
    entered = 0
    for b in batches:
        entered += sum(1 for r in L.read_csv(b) if (r.get("clip_quality_label") or "").strip())
    lab = L.read_csv(L.WORK / "labeled_output" / "segment_intelligence_labeled.csv")
    graded = [r for r in lab if r.get("clip_quality_classification") in LABELS and r.get("evidence_type") in EVID]
    cls = Counter(r["clip_quality_classification"] for r in graded)
    nv = len({r["source_video_id"] for r in graded})
    annotators = Counter(r.get("annotator_id") for r in lab)
    synthetic = (L.WORK / "labeled_output" / "SYNTHETIC_TEST_OUTPUT_DO_NOT_TRAIN.txt").exists()

    def status(cur, tgt):
        return "MET" if cur >= tgt else f"short by {tgt - cur}"
    rows = [("Graded segments (Weak..Excellent, evidence E1-E3)", T["min_labeled_segments"], len(graded)),
            ("Source videos among graded segments", T["min_source_videos"], nv),
            ("Distinct label classes", T["min_classes"], len(cls))]
    for k in LABELS:
        rows.append((f"Examples of class {k}", T["min_per_class"], cls.get(k, 0)))
    rows.append(("Ideal graded segments (before model evaluation)", T["ideal_labeled_segments"], len(graded)))
    ready = len(graded) >= T["min_labeled_segments"] and nv >= T["min_source_videos"] and len(cls) >= T["min_classes"] and all(v >= T["min_per_class"] for v in cls.values()) and len(cls) >= T["min_classes"]
    lines = ["# Progress report", "", f"Generated {L.now()} from the files currently in `work\\`. It reports only what exists; nothing is assumed.", ""]
    if synthetic:
        lines += ["> **WARNING: work\\labeled_output was produced in synthetic test mode. It is NOT real data and must not be used for training.**", ""]
    lines += ["## Pipeline status", "| Step | Status |", "|---|---|",
              f"| 1. Registry (register_videos) | {len(reg)} video(s) registered; with video file {sum(1 for r in reg.values() if r['video_file'])}; with transcript file {sum(1 for r in reg.values() if r['transcript_file'])}; matched to dataset {sum(1 for r in reg.values() if r['in_cleaned_dataset'] == 'true')} |" if reg else "| 1. Registry (register_videos) | **not run yet** |",
              f"| 2. Transcripts in work\\transcripts | {sum(origins.values())} ({dict(origins)}) |" if origins else "| 2. Transcripts in work\\transcripts | none yet |",
              f"| 3. Audio-peak windows | {n_peaks} video(s) |" if n_peaks else "| 3. Audio-peak windows | none yet (optional) |",
              f"| 4. Annotation queue | {len(master)} candidate row(s), {len({r['source_video_id'] for r in master})} video(s), {len(batches)} batch file(s) |" if master else "| 4. Annotation queue | **not built yet** |",
              f"| 5. Labels entered in batch files (not yet validated) | {entered} |",
              f"| 6. Validated labeled segments | {len(lab)} valid row(s); graded {len(graded)} |" if lab else "| 6. Validated labeled segments | none yet |", "",
              "## Targets (project thresholds, not a guarantee of model quality)", "| Requirement | Target | Current | Status |", "|---|---|---|---|"]
    for name, tgt, cur in rows:
        lines.append(f"| {name} | {tgt} | {cur} | {status(cur, tgt)} |")
    lines += ["", f"Class counts: {dict(cls) or 'none'} | Annotators: {dict(annotators) or 'none'}", "",
              f"**Stage 4 readiness: {'READY - thresholds met (real-data check still needed on label quality and agreement)' if ready else 'NOT READY'}**", "", "## Suggested next action"]
    if not reg:
        lines.append("Put video and/or transcript files in `inputs\\` and run `python scripts\\register_videos.py`.")
    elif not origins and not n_peaks and not any(r.get("manual_note") for r in master):
        lines.append("Add transcripts (`import_transcripts.py`), or optionally `transcribe_local.py` / `audio_peaks.py`, or manual marks, then build the queue.")
    elif not master:
        lines.append("Run `python scripts\\build_queue.py`.")
    elif entered == 0:
        lines.append("Copy a file from `work\\batches` (add your name), annotate it following `docs\\ANNOTATION_GUIDE.md`, then validate.")
    elif not lab:
        lines.append("Run `python scripts\\validate_annotations.py --sheets <your filled batch files>`.")
    elif not ready:
        short = [f"{n}: {t - c} more" for n, t, c in rows[:3 + len(LABELS)] if c < t]
        lines.append("Keep annotating. Shortfalls: " + "; ".join(short) + ". Aim to double-annotate about 10% of rows with a second person.")
    else:
        lines.append("Thresholds met. Check `labeled_output\\annotation_report.md` (agreement, circularity warning), then follow `docs\\STAGE4_TRAINING.md`.")
    text = "\n".join(lines) + "\n"
    (L.WS / "PROGRESS_REPORT.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
