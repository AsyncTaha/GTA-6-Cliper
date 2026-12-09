#!/usr/bin/env python3
"""AI-ASSISTED PRE-ANNOTATION (optional). Produces UNVERIFIED suggestions plus a human-review report. It never produces ground truth.

  run                 prepare a batch: locate video + transcript, extract a few frames, (optionally) ask an AI provider, pre-fill BLANK cells,
                      write work\\preannotated\\<batch>_preannotated.csv, details JSONL and the review report
  import-suggestions  import JSON answers you obtained yourself from any assistant (after `run --provider pack`)
  check               run the EXISTING validator over a pre-annotated sheet (with simulated human fields in a temp copy) to confirm values are valid

Examples (Windows CMD, from the workspace folder):
  python scripts\\preannotate.py run --batch work\\batches\\batch_001.csv --video "C:\\videos\\clip.mp4" --transcript "C:\\videos\\clip.srt" --limit 5
  python scripts\\preannotate.py run --batch work\\batches\\batch_001.csv --provider ollama --model <vision-model> --limit 5
  python scripts\\preannotate.py run --batch work\\batches\\batch_001.csv --provider pack --limit 5
  python scripts\\preannotate.py import-suggestions --batch work\\batches\\batch_001.csv --responses my_answers.jsonl

Rules: original columns/cells are preserved; only BLANK cells can be filled; rows a human already touched are skipped; annotator_id, annotation_date,
evidence_type_used and label_confidence are NEVER filled, so AI-prefilled rows FAIL the validator until a human reviews them (see finalize_reviewed.py).
Default provider is 'none' (no AI is called, nothing is judged)."""
import argparse, json, subprocess, sys, tempfile, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wslib as L
import preann_lib as P


def write_output(path, header, rows, force):
    path = Path(path)
    target = path
    mpath = lambda t: Path(str(t) + ".manifest.json")
    if path.exists():
        m = json.loads(mpath(path).read_text(encoding="utf-8")) if mpath(path).exists() else None
        if (not m or m.get("sha256") != P.sha256_file(path)) and not force:
            target = path.with_name(path.stem + "." + time.strftime("%Y%m%d%H%M%S") + path.suffix)
            print(f"  NOTE: {path.name} was changed by hand (or is not tool-generated); NOT overwritten. Writing {target.name} instead.")
    P.write_sheet(target, header, rows)
    mpath(target).write_text(json.dumps({"sha256": P.sha256_file(target), "written_at_utc": L.now()}, indent=1), encoding="utf-8")
    return target


def schema_check(sheet):
    header, rows = P.read_sheet(sheet)
    tmp = Path(tempfile.mkdtemp(prefix="preann_check_"))
    n_touched = 0
    for r in rows:
        if P.is_touched(r):
            n_touched += 1
            r["annotator_id"] = r.get("annotator_id") or "schema_check"
            if not r.get("evidence_type_used"):
                r["evidence_type_used"] = "human_review"
            if (r.get("clip_quality_label") or "").strip() and not r.get("label_confidence"):
                r["label_confidence"] = "0.5"
    f = tmp / "check.csv"
    P.write_sheet(f, header, rows)
    subprocess.run([sys.executable, str(L.WS / "scripts" / "validate_annotations.py"), "--sheets", str(f), "--out-dir", str(tmp / "out")], capture_output=True, text=True)
    errs = L.read_csv(tmp / "out" / "annotation_errors.csv")
    valid = len(L.read_csv(tmp / "out" / "segment_intelligence_labeled.csv"))
    return {"touched_rows": n_touched, "valid_after_simulated_human_fields": valid, "errors": [(e["segment_id"], e["errors"]) for e in errs]}


def make_ctx(args, policy):
    prov_cfg = json.loads(P.PROVIDERS_PATH.read_text(encoding="utf-8")) if P.PROVIDERS_PATH.exists() else {}
    name = args.provider or prov_cfg.get("default_provider", "none")
    provider = P.make_provider(name, args, prov_cfg)
    backend = None
    if args.frames != 0 and not args.no_frames:
        backend = P.pick_backend(args.frame_backend)
    return P.Ctx(args, policy, provider, backend, L.load_registry(), args.run_id or ("run_" + time.strftime("%Y%m%dT%H%M%S")), prov_cfg)


def paths(args):
    stem = Path(args.batch).stem
    od = Path(args.out_dir)
    return stem, od / f"{stem}_preannotated.csv", od / f"{stem}_ai_details.jsonl"


def finish(args, header, rows, details_path, policy):
    details = P.load_details(details_path)
    out_header, out_rows = P.build_rows(header, rows, details, policy)
    stem, out_csv, _ = paths(args)
    target = write_output(out_csv, out_header, out_rows, args.force)
    print(f"  pre-annotated sheet: {target}")
    if not args.no_report:
        import review_report
        html, q = review_report.build_report(target, details_path)
        print(f"  review report:       {html}\n  review queue (csv):  {q}")
    if args.validate_check:
        res = schema_check(target)
        print(f"  validator schema check: {res['touched_rows']} row(s) with AI/human content; {res['valid_after_simulated_human_fields']} would pass once a human adds annotator_id/evidence/confidence")
        for sid, e in res["errors"][:15]:
            print(f"    - {sid}: {e}")
    return target


def cmd_run(args):
    policy = P.load_policy(args.policy)
    header, rows = P.read_sheet(args.batch)
    miss = P.check_schema(header)
    if miss:
        sys.exit("This does not look like an annotation sheet; missing columns: " + ", ".join(miss[:8]))
    _, _, details_path = paths(args)
    ctx = make_ctx(args, policy)
    if ctx.provider.name not in ("none", "pack"):
        print(f"provider: {ctx.provider.name} model={ctx.provider.model}. Frames and transcript text for each candidate are sent to this provider.")
    else:
        print("provider: none -> no AI analysis; preparing frames, transcript context and the review report only." if ctx.provider.name == "none"
              else "provider: pack -> exporting prompt+frames per candidate for you to use with any assistant.")
    if ctx.backend is None and args.frames != 0 and not args.no_frames:
        print("  note: no frame backend found (pip install av pillow, or ffmpeg on PATH). Continuing without frames (transcript-only).")
    elif ctx.backend:
        print(f"  frame backend: {ctx.backend.name}")
    details = P.load_details(details_path)
    wanted = set(args.segments.split(",")) if args.segments else None
    todo, n_skip_touched = [], 0
    for r in rows[args.offset:]:
        sid = r["segment_id"]
        if wanted is not None and sid not in wanted:
            continue
        if P.is_touched(r):
            if sid not in details:
                P.append_detail(details_path, {"segment_id": sid, "run_id": ctx.run_id, "provider": ctx.provider.name, "model": "", "status": "SKIPPED_ALREADY_ANNOTATED",
                                               "error": "", "created_at_utc": L.now(), "evidence": {}, "context": {}, "ai": {}, "raw_response": ""})
                n_skip_touched += 1
            continue
        d = details.get(sid)
        if d and not args.redo and not d["status"].startswith("ERROR") and d["provider"] == ctx.provider.name and d.get("model", "") == getattr(ctx.provider, "model", ""):
            continue
        todo.append(r)
    if args.limit:
        todo = todo[: args.limit]
    print(f"batch: {len(rows)} row(s) | to process now: {len(todo)} | skipped (already annotated by a human): {n_skip_touched}")
    counts = {}
    for i, r in enumerate(todo, 1):
        rec = P.process_candidate(r, ctx)
        P.append_detail(details_path, rec)
        counts[rec["status"]] = counts.get(rec["status"], 0) + 1
        ev = rec["evidence"]
        print(f"  [{i}/{len(todo)}] {rec['segment_id']}: {rec['status']}  frames={len(ev.get('frames', []))} transcript={'yes' if ev.get('has_transcript') else 'no'}" + (f"  error={rec['error'][:2000]}" if rec["error"] else ""))
    print("  status counts this run:", counts or "nothing to process")
    finish(args, header, rows, details_path, policy)
    try:
        import resource
        print(f"  peak memory (this process): {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024:.0f} MB")
    except ImportError:
        pass


def cmd_import(args):
    policy = P.load_policy(args.policy)
    header, rows = P.read_sheet(args.batch)
    _, _, details_path = paths(args)
    details = P.load_details(details_path)
    run_id = args.run_id or ("import_" + time.strftime("%Y%m%dT%H%M%S"))
    n_ok = n_bad = 0
    for ln, line in enumerate(Path(args.responses).read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
            sid = item["segment_id"]
            prev = details.get(sid)
            if prev is None or not prev.get("evidence"):
                raise ValueError("no evidence record for this segment; run `preannotate.py run --provider pack` for it first")
            row = next((r for r in rows if r["segment_id"] == sid), None)
            if row is None or P.is_touched(row):
                raise ValueError("segment not in this batch, or already annotated by a human")
            resp = item["response"]
            text = resp if isinstance(resp, str) else json.dumps(resp)
            ev = prev["evidence"]
            rec = {"segment_id": sid, "run_id": run_id, "provider": "manual_import", "model": str(item.get("model", ""))[:80], "status": "", "error": "",
                   "created_at_utc": L.now(), "evidence": ev, "context": prev.get("context", {}), "ai": {}, "raw_response": text[:6000]}
            rec = P.finish_with_response(rec, text, {"frames_count": len(ev.get("frames", [])), "has_transcript": ev.get("has_transcript", False)}, policy)
            P.append_detail(details_path, rec)
            n_ok += rec["status"] == "AI_UNVERIFIED"
            n_bad += rec["status"] != "AI_UNVERIFIED"
            print(f"  line {ln}: {sid}: {rec['status']}" + (f" ({rec['error'][:2000]})" if rec["error"] else ""))
        except Exception as e:
            n_bad += 1
            print(f"  line {ln}: REJECTED - {type(e).__name__}: {e}")
    print(f"imported {n_ok} response(s); {n_bad} problem(s)")
    finish(args, header, rows, details_path, policy)


def cmd_check(args):
    res = schema_check(args.sheet)
    print(json.dumps(res, indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    def common(p):
        p.add_argument("--batch", required=True, help="annotation sheet CSV (from build_queue.py)")
        p.add_argument("--out-dir", default=str(L.WORK / "preannotated"))
        p.add_argument("--policy", default=None)
        p.add_argument("--run-id", default=None)
        p.add_argument("--force", action="store_true", help="overwrite a pre-annotated output even if it was edited by hand")
        p.add_argument("--no-report", action="store_true")
        p.add_argument("--validate-check", action="store_true", help="also run the existing validator over the output (temp copy, simulated human fields)")
    r = sub.add_parser("run")
    common(r)
    r.add_argument("--provider", choices=["none", "pack", "ollama", "openai_compat", "gemini_native"], default=None)
    r.add_argument("--model", default=None)
    r.add_argument("--base-url", default=None)
    r.add_argument("--api-key-env", default=None, help="NAME of the environment variable holding the key (never the key itself)")
    r.add_argument("--video", default=None, help="video file for the candidates (use with --key if the batch has several videos)")
    r.add_argument("--transcript", default=None, help="SRT/VTT/JSON/TXT transcript for that video")
    r.add_argument("--key", default=None, help="source_video_id the --video/--transcript belong to (default: all rows)")
    r.add_argument("--limit", type=int, default=0, help="process at most N candidates this run (batch-wise, low memory)")
    r.add_argument("--offset", type=int, default=0)
    r.add_argument("--segments", default=None, help="comma-separated segment_ids")
    r.add_argument("--frames", type=int, default=None, help="frames per candidate (default from policy; 0 = none)")
    r.add_argument("--no-frames", action="store_true")
    r.add_argument("--frame-backend", default="auto", choices=["auto", "av", "ffmpeg", "opencv"])
    r.add_argument("--redo", action="store_true")
    r.set_defaults(fn=cmd_run)
    i = sub.add_parser("import-suggestions")
    common(i)
    i.add_argument("--responses", required=True, help="JSONL: {\"segment_id\": ..., \"response\": <JSON object or text>, \"model\": optional}")
    i.set_defaults(fn=cmd_import)
    c = sub.add_parser("check")
    c.add_argument("--sheet", required=True)
    c.set_defaults(fn=cmd_check)
    a = ap.parse_args()
    try:
        a.fn(a)
    except (P.PolicyError, P.FrameError, ValueError) as e:
        sys.exit(f"error: {e}")


if __name__ == "__main__":
    main()

