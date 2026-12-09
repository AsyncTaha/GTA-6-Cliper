#!/usr/bin/env python3
"""FINALIZE a human-reviewed pre-annotated sheet.

    python scripts\\finalize_reviewed.py --reviewed work\\annotations\\batch_001_review.csv --validate

Input: a COPY of work\\preannotated\\<batch>_preannotated.csv that YOU reviewed. For every row you checked, set human_review_status to
  verified    you watched the moment and agree with the AI-prefilled values as they are
  edited      you watched it and changed or added values
  rejected_ai you watched it and discard the AI suggestions (values equal to the AI's are cleared)
and fill annotator_id, evidence_type_used and label_confidence yourself.
Rows with AI-prefilled values and an EMPTY human_review_status are NOT exported (they are unreviewed AI output).
Rows the AI did not fill (annotated from scratch by you, or skipped) pass through as manual rows.
Output: the exact annotation-sheet columns (+ ai_assist_status) for validate_annotations.py, and a provenance CSV recording what the AI suggested and what you changed,
so AI-assisted labels can be told apart (and audited) later. This script never changes the schema or validator rules."""
import argparse, subprocess, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wslib as L
import preann_lib as P

AI_LIKE = {"ai", "llm", "bot", "auto", "model", "assistant", "gpt", "claude", "ollama"}
STATUSES = {"verified", "edited", "rejected_ai"}


def same(a, b):
    a, b = (a or "").strip().lower(), (b or "").strip().lower()
    try:
        return float(a) == float(b)
    except ValueError:
        return a == b


def all_details():
    d = {}
    for p in sorted((L.WORK / "preannotated").glob("*_ai_details.jsonl")):
        d.update(P.load_details(p))
    return d


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--reviewed", required=True)
    ap.add_argument("--out", default=None)
    ap.add_argument("--details", default=None, help="ai_details.jsonl (default: all in work\\preannotated)")
    ap.add_argument("--policy", default=None)
    ap.add_argument("--validate", action="store_true", help="run the existing validator on the result (temp folder) and print its outcome")
    a = ap.parse_args()
    pol = P.load_policy(a.policy)
    header, rows = P.read_sheet(a.reviewed)
    miss = P.check_schema(header)
    if miss:
        sys.exit("not an annotation sheet; missing columns: " + ", ".join(miss[:8]))
    details = P.load_details(a.details) if a.details else all_details()
    out_rows, prov, problems = [], [], []
    n_unrev = n_excl_err = 0
    for r in rows:
        sid = r["segment_id"]
        ai_status = (r.get("ai_status") or "").split(":")[0]
        status = (r.get("human_review_status") or "").strip().lower()
        d = details.get(sid, {})
        ai = d.get("ai") or {}
        filled = [f for f in (r.get("ai_fields_filled") or "").split("|") if f]
        ai_prefilled = ai_status == "AI_UNVERIFIED" and bool(filled)
        if not ai_prefilled:
            if status and status not in STATUSES:
                problems.append((sid, f"human_review_status {status!r} not recognised (use verified, edited, rejected_ai)"))
                n_excl_err += 1
                continue
            out_rows.append((r, "manual" if not ai_status.startswith("AI") else "manual_ai_nothing_prefilled", [], ""))
            continue
        if not status:
            n_unrev += 1
            continue
        if status not in STATUSES:
            problems.append((sid, f"human_review_status {status!r} not recognised (use verified, edited, rejected_ai)"))
            n_excl_err += 1
            continue
        ann = (r.get("annotator_id") or "").strip()
        if not ann or ann.lower() in AI_LIKE or ann.lower().startswith(("ai:", "ai_")) or ann.lower() == (r.get("ai_provider") or "x").lower():
            problems.append((sid, "annotator_id must be YOU (human), not blank or an AI name"))
            n_excl_err += 1
            continue
        orig = {}
        for f in filled:
            if f == "clip_quality_label":
                orig[f] = ai.get("label", {}).get("final", "")
            elif f in ai.get("accepted", {}):
                orig[f] = P.fmt_value(ai["accepted"][f]["value"])
        changed = [f for f, v in orig.items() if not same(r.get(f), v)]
        if status in ("verified", "edited"):
            if not (r.get("evidence_type_used") or "").strip():
                problems.append((sid, "evidence_type_used is empty (you must state how you judged it)"))
                n_excl_err += 1
                continue
            if (r.get("clip_quality_label") or "").strip() and not (r.get("label_confidence") or "").strip():
                problems.append((sid, "label_confidence is empty (your confidence, 0-1)"))
                n_excl_err += 1
                continue
            if status == "verified" and changed:
                problems.append((sid, f"marked verified but values differ from the AI's ({', '.join(changed[:4])}); recorded as edited"))
                status = "edited"
            elif status == "edited" and not changed:
                problems.append((sid, "marked edited but no AI-prefilled value changed (kept as edited; check you meant this)"))
        else:                                                    # rejected_ai: clear cells that still equal the AI's value
            for f, v in orig.items():
                if same(r.get(f), v):
                    r[f] = ""
        out_rows.append((r, status, changed, ai.get("label", {}).get("final", "")))
    # automation-bias warning
    ver = [x for x in out_rows if x[1] == "verified"]
    unchanged_rate = (sum(1 for x in ver if not x[2]) / len(ver)) if ver else 0.0
    out_path = Path(a.out) if a.out else L.WORK / "annotations" / (Path(a.reviewed).stem.replace("_review", "") + "_final.csv")
    cols = list(P.FIELDS) + ["ai_assist_status"]
    final = []
    for r, st, changed, ai_lab in out_rows:
        n = {c: r.get(c, "") for c in P.FIELDS}
        n["ai_assist_status"] = st
        final.append(n)
        if st in STATUSES:
            prov.append({"segment_id": r["segment_id"], "ai_assist_status": st, "ai_provider": r.get("ai_provider", ""), "ai_model": r.get("ai_model", ""),
                         "ai_run_id": r.get("ai_run_id", ""), "ai_suggested_label": ai_lab, "human_label": r.get("clip_quality_label", ""),
                         "label_changed": "true" if (ai_lab and (r.get("clip_quality_label") or "") != ai_lab) else "false", "fields_changed": "|".join(changed),
                         "annotator_id": r.get("annotator_id", "")})
    P.write_sheet(out_path, cols, final)
    prov_path = out_path.with_name(out_path.stem + "_provenance.csv")
    L.write_csv(prov_path, prov, ["segment_id", "ai_assist_status", "ai_provider", "ai_model", "ai_run_id", "ai_suggested_label", "human_label", "label_changed", "fields_changed", "annotator_id"])
    counts = {}
    for x in out_rows:
        counts[x[1]] = counts.get(x[1], 0) + 1
    print(f"final sheet: {out_path}  ({len(final)} row(s))\nprovenance:  {prov_path}\nexported by status: {counts}")
    print(f"not exported: {n_unrev} AI-prefilled row(s) with no human_review_status; {n_excl_err} row(s) with problems")
    for sid, why in problems:
        print(f"  - {sid}: {why}")
    if len(ver) >= 10 and unchanged_rate >= pol["high_unchanged_rate_warning"]:
        print(f"  WARNING: {unchanged_rate:.0%} of your 'verified' rows have values identical to the AI's. If you did not watch each clip, "
              "these are AI labels, not human labels. Re-check a random sample of them before training.")
    if a.validate:
        tmp = Path(tempfile.mkdtemp(prefix="final_check_"))
        r = subprocess.run([sys.executable, str(L.WS / "scripts" / "validate_annotations.py"), "--sheets", str(out_path), "--out-dir", str(tmp)], capture_output=True, text=True)
        print("\n--- existing validator (temp output, nothing written to work\\labeled_output) ---")
        print(r.stdout.strip()[-1500:])
    print("\nNext: python scripts\\validate_annotations.py --sheets " + str(out_path))


if __name__ == "__main__":
    main()
