#!/usr/bin/env python3
"""Build the HUMAN-REVIEW REPORT for a pre-annotated sheet: one card per candidate with times, frames, transcript context, AI suggestions
(with evidence basis and confidence), what was withheld, and exactly what a human must verify. Static HTML (no scripts, works offline) + a CSV queue.

    python scripts\\review_report.py --preannotated work\\preannotated\\batch_001_preannotated.csv

Everything shown from an AI is labelled UNVERIFIED. Transcript text is HTML-escaped."""
import argparse, html, os, sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wslib as L
import preann_lib as P

CSS = ("body{font-family:Segoe UI,Arial,sans-serif;margin:24px;max-width:1100px;color:#1a1a1a}h1{font-size:22px}h2{font-size:17px;margin:0 0 6px}"
       ".banner{background:#fff4e5;border:1px solid #f0b46c;padding:10px 14px;border-radius:6px;margin:12px 0}"
       ".card{border:1px solid #ccc;border-radius:8px;padding:12px 14px;margin:16px 0}.badge{display:inline-block;padding:2px 8px;border-radius:10px;font-size:12px;background:#eee}"
       ".b-ai{background:#ffe0e0}.b-none{background:#e8e8e8}.b-skip{background:#dfe8ff}.b-err{background:#ffcccc}"
       ".frames img{height:150px;margin:2px 4px 2px 0;border:1px solid #bbb}table{border-collapse:collapse;font-size:13px;margin:6px 0}"
       "td,th{border:1px solid #ddd;padding:3px 8px;text-align:left;vertical-align:top}.in{background:#fffbe0}.ctx{color:#777}.small{font-size:12px;color:#555}")


def esc(x):
    return html.escape(str(x if x is not None else ""))


def badge(status):
    cls = "b-ai" if status.startswith("AI_UNVERIFIED") else "b-skip" if status.startswith("SKIPPED") else "b-err" if status.startswith(("ERROR", "NO_EVIDENCE")) else "b-none"
    return f'<span class="badge {cls}">{esc(status)}</span>'


def build_report(pre_csv, details_path, out_dir=None):
    pre_csv = Path(pre_csv)
    out_dir = Path(out_dir) if out_dir else L.WORK / "review"
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = pre_csv.stem.replace("_preannotated", "")
    header, rows = P.read_sheet(pre_csv)
    details = P.load_details(details_path)
    processed = [r for r in rows if r.get("ai_status")]
    cnt = Counter((r["ai_status"].split(":")[0]) for r in processed)
    h = [f"<html><head><meta charset='utf-8'><title>Review report - {esc(stem)}</title><style>{CSS}</style></head><body>",
         f"<h1>Human-review report - {esc(stem)}</h1>",
         "<div class='banner'><b>Everything produced by an AI here is an UNVERIFIED suggestion, not ground truth.</b> Watch each moment yourself, then fill your own annotation "
         "(annotator_id, evidence_type_used, label_confidence are never pre-filled). Transcript-based and frame-based evidence are labelled separately. "
         "Frames are a few stills; they cannot show motion or audio.</div>",
         f"<p class='small'>Generated {esc(L.now())} | rows in sheet: {len(rows)} | processed: {len(processed)} | status: {esc(dict(cnt))}</p>"]
    queue = []
    for r in processed:
        d = details.get(r["segment_id"], {})
        ev, ctx, ai = d.get("evidence", {}), d.get("context", {}), d.get("ai", {})
        flags = ev.get("timing_flags", [])
        prio = 1 if (flags or r["ai_status"].startswith(("ERROR", "NO_EVIDENCE"))) else 2 if r.get("ai_suggested_label") else 3
        queue.append({"review_priority": prio, "segment_id": r["segment_id"], "start_hms": r.get("start_hms", ""), "start_seconds": r["start_seconds"], "end_seconds": r["end_seconds"],
                      "ai_status": r["ai_status"], "evidence_basis": r.get("ai_evidence_basis", ""), "ai_suggested_label": r.get("ai_suggested_label", ""),
                      "ai_overall_confidence": r.get("ai_overall_confidence", ""), "fields_prefilled": r.get("ai_fields_filled", ""),
                      "fields_withheld": r.get("ai_fields_withheld", ""), "timing_flags": "|".join(flags), "needs_human_verification": r.get("ai_needs_human_verification", "")})
        h.append("<div class='card'>")
        h.append(f"<h2>{esc(r['segment_id'])} {badge(r['ai_status'])}</h2>")
        h.append(f"<p><b>{esc(r.get('start_hms', ''))}</b> &rarr; {esc(r['end_seconds'])} s (start {esc(r['start_seconds'])} s, {esc(r.get('segment_duration_seconds', ''))} s long) | "
                 f"video: {esc(r.get('source_video_title', ''))} | queue source: {esc(r.get('candidate_source', ''))} (sampling aid only)</p>")
        if r["ai_status"].startswith("SKIPPED"):
            h.append("<p>Already annotated by a human; left untouched.</p></div>")
            continue
        h.append(f"<p class='small'>Evidence: frames {len(ev.get('frames', []))} ({esc(ev.get('frame_backend', ''))}) | transcript: {'yes' if ev.get('has_transcript') else 'no'} "
                 f"({esc(ev.get('transcript_source', ''))}) | video found: {ev.get('video_found')} | provider: {esc(r.get('ai_provider', ''))} {esc(r.get('ai_model', ''))}"
                 + (f" | frame problem: {esc(ev.get('frame_error'))}" if ev.get("frame_error") else "") + "</p>")
        if flags:
            h.append("<p><b>Timing/identity checks to resolve first:</b> " + esc(", ".join(flags)) + "</p>")
        if ev.get("frames"):
            h.append("<div class='frames'>" + "".join(f"<img src='{esc(os.path.relpath(p, out_dir).replace(os.sep, '/'))}' title='{esc(Path(p).name)}'>" for p in ev["frames"]) + "</div>")
        if ctx.get("lines"):
            h.append("<table><tr><th>time</th><th>zone</th><th>transcript text (may be wrong)</th></tr>" +
                     "".join(f"<tr class='{'in' if x['zone'] == 'in' else 'ctx'}'><td>{x['start']:.0f}s</td><td>{esc(x['zone'])}</td><td>{esc(x['text'])}</td></tr>" for x in ctx["lines"]) + "</table>")
            s = ctx.get("signals", {})
            h.append(f"<p class='small'>Transcript signals (context only, not judgments): {esc(s)}</p>")
        if ai:
            h.append(f"<p><b>AI suggestions (UNVERIFIED)</b> - label suggested for pre-fill: <b>{esc(r.get('ai_suggested_label') or '(none)')}</b>"
                     f" | label confidence: {esc(ai['label'].get('confidence'))} | policy: {esc(', '.join(ai['label'].get('policy_notes', [])))}</p>")
            rows_t = []
            for k, a in ai.get("accepted", {}).items():
                rows_t.append(f"<tr><td>{esc(k)}</td><td>{esc(P.fmt_value(a['value']))}</td><td>{esc(a['basis'])}</td><td>{a['confidence']}</td>"
                              f"<td>{'pre-filled' if a['prefill'] else 'shown here only (policy)'}</td><td>{esc(a['evidence'])}</td></tr>")
            for k, why in ai.get("withheld", {}).items():
                rows_t.append(f"<tr><td>{esc(k)}</td><td>&mdash;</td><td></td><td></td><td>left blank: {esc(why)}</td><td></td></tr>")
            if rows_t:
                h.append("<table><tr><th>field</th><th>suggested</th><th>basis</th><th>confidence</th><th>what happened</th><th>AI's evidence note</th></tr>" + "".join(rows_t) + "</table>")
            if ai.get("uncertainties"):
                h.append("<p><b>AI-stated uncertainties:</b> " + esc("; ".join(ai["uncertainties"])) + "</p>")
        h.append("<p><b>Needs human verification:</b> " + esc(r.get("ai_needs_human_verification", "")) + "</p>")
        if r.get("video_file"):
            h.append(f"<p class='small'>Open: {esc(r['video_file'])} at {esc(r.get('start_hms', ''))}</p>")
        h.append("</div>")
    h.append("<h2>When you finish a row</h2><ol><li>Watch the moment (not only the frames).</li><li>Correct or clear any value you disagree with.</li>"
             "<li>Fill annotator_id, evidence_type_used, label_confidence.</li><li>Set human_review_status to verified, edited or rejected_ai.</li></ol></body></html>")
    html_path = out_dir / f"{stem}_review_report.html"
    html_path.write_text("\n".join(h), encoding="utf-8")
    queue.sort(key=lambda q: q["review_priority"])
    qpath = out_dir / f"{stem}_review_queue.csv"
    L.write_csv(qpath, queue, ["review_priority", "segment_id", "start_hms", "start_seconds", "end_seconds", "ai_status", "evidence_basis", "ai_suggested_label",
                               "ai_overall_confidence", "fields_prefilled", "fields_withheld", "timing_flags", "needs_human_verification"])
    return html_path, qpath


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--preannotated", required=True)
    ap.add_argument("--details", default=None)
    ap.add_argument("--out-dir", default=None)
    a = ap.parse_args()
    pre = Path(a.preannotated)
    details = a.details or str(pre.with_name(pre.stem.replace("_preannotated", "") + "_ai_details.jsonl"))
    html_path, q = build_report(pre, details, a.out_dir)
    print(f"report: {html_path}\nqueue:  {q}")


if __name__ == "__main__":
    main()
