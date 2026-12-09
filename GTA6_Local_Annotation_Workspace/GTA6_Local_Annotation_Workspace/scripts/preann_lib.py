"""Pre-annotation library (AI-ASSISTED, UNVERIFIED suggestions only).

Design rules enforced here (not left to the AI):
- The annotation schema and the validator are reused as-is (constants are imported from validate_annotations / build_queue).
- AI output is never ground truth: it is only written into cells that are BLANK, never into human-owned columns, and a row can only pass the
  validator after a human fills annotator_id / evidence_type_used / label_confidence (see finalize_reviewed.py).
- Transcript cue words are never used to create a quality label. A label can only come from a provider that was given frames AND transcript.
- Every accepted/withheld field is recorded with its evidence basis (transcript | visual | both) and a confidence.
Standard library only; optional extras (av+pillow, ffmpeg or opencv) are used only for frame extraction. Python 3.11 compatible."""
import base64, csv, hashlib, json, os, re, shutil, socket, subprocess, sys, time
import urllib.error, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wslib as L
import build_queue as BQ
import validate_annotations as V

FIELDS = list(BQ.FIELDS)
ANNOT_COLS = list(BQ.ANNOTATE)
AI_COLS = ["ai_status", "ai_provider", "ai_model", "ai_run_id", "ai_evidence_basis", "ai_overall_confidence", "ai_suggested_label", "ai_rationale",
           "ai_needs_human_verification", "ai_fields_filled", "ai_fields_withheld", "human_review_status"]
BASES = ("transcript", "visual", "both")
RATING_AI = [r for r in V.RATINGS]
BOOL_AI = list(V.BOOLS)
TEXT_AI = ["main_event", "event_description", "setup", "payoff"]
AI_ALLOWED = set(RATING_AI + BOOL_AI + TEXT_AI + ["hook_type", "event_category"])
POLICY_PATH = L.WS / "config" / "preannotate_policy.json"
PROVIDERS_PATH = L.WS / "config" / "ai_providers.json"

DEFAULT_POLICY = {
    "max_ai_label": "Strong", "min_label_confidence": 0.6, "min_field_confidence": 0.5, "require_frames_for_label": True, "min_frames_for_label": 3,
    "require_transcript_for_label": True, "transcript_only_confidence_cap": 0.5,
    "transcript_only_allowed_fields": ["humor", "emotional_reaction", "story_clarity", "subtitles_would_help"],
    "never_fill_fields": ["annotator_id", "annotation_date", "evidence_type_used", "label_confidence", "adjust_start_seconds", "adjust_end_seconds",
                          "time_to_hook_seconds", "audio_interest", "has_dead_time", "notes"],
    "speculative_fields": ["replay_potential", "retention_potential", "shareability"], "prefill_speculative_fields": False,
    "text_fields": list(TEXT_AI), "prefill_text_fields": False,
    "frames": {"count": 4, "width": 448, "jpeg_quality": 80, "context_before_seconds": 10, "context_after_seconds": 10, "max_transcript_chars": 1800},
    "high_unchanged_rate_warning": 0.9}


class PolicyError(Exception):
    pass


def load_policy(path=None):
    p = Path(path) if path else POLICY_PATH
    pol = json.loads(json.dumps(DEFAULT_POLICY))
    if p.exists():
        try:
            with open(p, encoding="utf-8") as fh:
                user = json.load(fh)
        except json.JSONDecodeError as e:
            raise PolicyError(f"policy file is not valid JSON: {p} ({e})")
        for k, v in user.items():
            if k.startswith("_"):
                continue
            if k == "frames" and isinstance(v, dict):
                pol["frames"].update(v)
            else:
                pol[k] = v
    if pol["max_ai_label"] not in V.LABELS:
        raise PolicyError("max_ai_label must be one of " + ", ".join(V.LABELS))
    return pol


# ------------------------------------------------------------------ sheet I/O (preserves every original column and cell)
def read_sheet(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        header = list(rd.fieldnames or [])
        rows = [dict(r) for r in rd]
    return header, rows


def write_sheet(path, header, rows):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=header, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in header})


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_touched(row):
    """True if a human already entered anything in the annotation columns (notes alone do not count). Such rows are never modified."""
    return any((row.get(c) or "").strip() for c in ANNOT_COLS if c != "notes")


def check_schema(header):
    missing = [c for c in FIELDS if c not in header]
    return missing


# ------------------------------------------------------------------ transcript context
def load_cues(key, reg_row, override=None):
    """Returns (cues|None, source, error)."""
    try:
        if override:
            return L.read_transcript_file(override), "override_file", ""
        jp = L.WORK / "transcripts" / f"{key}.json"
        if jp.exists():
            return json.loads(jp.read_text(encoding="utf-8")), "work_transcripts", ""
        tf = (reg_row or {}).get("transcript_file")
        if tf and Path(tf).exists():
            return L.read_transcript_file(tf), "registry_file", ""
    except Exception as e:
        return None, "error", f"{type(e).__name__}: {e}"
    return None, "missing", ""


def transcript_context(cues, start, end, pre, post, max_chars):
    lines = []
    for c in cues:
        s = float(c["start"])
        e = s + float(c.get("duration", 2))
        if e < start - pre or s > end + post:
            continue
        zone = "in" if (s < end and e > start) else ("before" if e <= start else "after")
        lines.append({"start": round(s, 2), "end": round(e, 2), "text": str(c["text"]), "zone": zone})
    inwin = [x for x in lines if x["zone"] == "in"]
    dur = max(end - start, 1.0)
    text_in = " ".join(x["text"] for x in inwin)
    gaps, prev = [], None
    for x in inwin:
        if prev is not None and x["start"] - prev > 3:
            gaps.append(round(x["start"] - prev, 1))
        prev = x["end"]
    cover = sum(max(0.0, min(x["end"], end) - max(x["start"], start)) for x in inwin) / dur
    total = 0
    kept = []
    for x in lines:                                                  # cap total characters sent/shown
        total += len(x["text"])
        if total > max_chars:
            break
        kept.append(x)
    return {"lines": kept, "text_in_window": text_in[:max_chars],
            "signals": {"cues_in_window": len(inwin), "words_in_window": len(text_in.split()), "words_per_second": round(len(text_in.split()) / dur, 2),
                        "gaps_over_3s": gaps, "speech_coverage": round(min(1.0, cover), 2)}}


def timing_flags(cues, duration, start, end):
    flags = []
    if duration and end > duration + 1:
        flags.append("window_beyond_video_duration")
    if cues is not None and len(cues) > 0:
        last = max(float(c["start"]) + float(c.get("duration", 0)) for c in cues)
        if duration and last > duration + 10:
            flags.append("transcript_longer_than_video_check_offset")
        if duration and duration > 120 and last < duration * 0.5:
            flags.append("transcript_covers_less_than_half_of_video")
        if not any(start <= float(c["start"]) <= end for c in cues):
            flags.append("no_caption_starts_inside_window")
    return flags


# ------------------------------------------------------------------ frame extraction (lightweight, one frame in memory at a time)
class FrameError(Exception):
    pass


def frame_times(start, end, n):
    if n <= 0:
        return []
    span = max(end - start, 0.5)
    fr = [0.05] if n == 1 else [0.05 + 0.90 * i / (n - 1) for i in range(n)]
    return [round(start + f * span, 2) for f in fr]


def _save_pil(img, path, width, quality):
    w, h = img.size
    if w > width:
        img = img.resize((width, max(1, int(h * width / w))))
    img.convert("RGB").save(str(path), "JPEG", quality=int(quality))


class AvPilBackend:
    name = "av+pillow"

    @staticmethod
    def available():
        try:
            import av, PIL  # noqa
            return True
        except ImportError:
            return False

    def extract(self, video, times, out_dir, width, quality):
        import av
        out = []
        c = av.open(str(video))
        try:
            vs = c.streams.video[0]
            for i, t in enumerate(times, 1):
                c.seek(int(t / vs.time_base), stream=vs, backward=True, any_frame=False)
                got, n = None, 0
                for frame in c.decode(vs):
                    n += 1
                    got = frame
                    ft = float(frame.pts * vs.time_base) if frame.pts is not None else None
                    if ft is None or ft >= t - 0.05 or n > 600:
                        break
                if got is None:
                    continue
                p = Path(out_dir) / f"f{i}_{t:.1f}s.jpg"
                _save_pil(got.to_image(), p, width, quality)
                out.append(str(p))
        finally:
            c.close()
        return out


class FfmpegBackend:
    name = "ffmpeg"

    @staticmethod
    def available():
        return shutil.which("ffmpeg") is not None

    def extract(self, video, times, out_dir, width, quality):
        out = []
        q = str(max(2, min(31, int(round(31 - quality * 0.29)))))   # map JPEG quality 1-100 to ffmpeg -q:v 2-31 (approximate)
        for i, t in enumerate(times, 1):
            p = Path(out_dir) / f"f{i}_{t:.1f}s.jpg"
            cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", str(t), "-i", str(video), "-frames:v", "1",
                   "-vf", f"scale='min({int(width)},iw)':-2", "-q:v", q, str(p)]
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            if r.returncode == 0 and p.exists() and p.stat().st_size > 0:
                out.append(str(p))
        return out


class CvBackend:
    name = "opencv"

    @staticmethod
    def available():
        try:
            import cv2  # noqa
            return True
        except ImportError:
            return False

    def extract(self, video, times, out_dir, width, quality):
        import cv2
        out = []
        cap = cv2.VideoCapture(str(video))
        try:
            for i, t in enumerate(times, 1):
                cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
                ok, fr = cap.read()
                if not ok:
                    continue
                h, w = fr.shape[:2]
                if w > width:
                    fr = cv2.resize(fr, (width, max(1, int(h * width / w))))
                p = Path(out_dir) / f"f{i}_{t:.1f}s.jpg"
                cv2.imwrite(str(p), fr, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
                out.append(str(p))
        finally:
            cap.release()
        return out


_BACKENDS = {"av": AvPilBackend, "ffmpeg": FfmpegBackend, "opencv": CvBackend}


def pick_backend(name="auto"):
    """Returns a backend instance or None when nothing usable is installed (caller falls back to transcript-only)."""
    if name == "auto":
        for cls in (AvPilBackend, FfmpegBackend, CvBackend):
            if cls.available():
                return cls()
        return None
    if name not in _BACKENDS:
        raise FrameError(f"unknown frame backend {name!r}; choose auto, av, ffmpeg or opencv")
    if not _BACKENDS[name].available():
        raise FrameError(f"frame backend {name!r} is not available on this machine")
    return _BACKENDS[name]()


def video_duration(path):
    try:
        import av
        with av.open(str(path)) as c:
            if c.duration:
                return c.duration / 1_000_000
    except Exception:
        pass
    return None


# ------------------------------------------------------------------ prompt, providers
RUBRIC_TEXT = ("Scale 0-10: 0 absent, 2-3 slight, 5 clearly present but ordinary, 7-8 strong, 10 exceptional. "
               "Fields: hook_strength (does the start grab attention), surprise, humor, chaos, action, suspense, emotional_reaction, visual_interest, "
               "unpredictability, replay_potential, shareability, story_clarity, standalone_context (understandable without the rest of the video), "
               "retention_potential, payoff_strength, clip_completeness, ending_quality, event_intensity. "
               "Booleans: understandable_without_full_video, strong_beginning, satisfying_payoff, suitable_for_vertical, requires_context, "
               "subtitles_would_help, suitable_for_15_60s_short, has_natural_cut_point, ending_encourages_replay. "
               "hook_type one of: " + ", ".join(sorted(V.HOOKS)) + ". event_category (list) from: " + ", ".join(sorted(V.CATS)) + ".")


def build_prompt(seg, duration, ctx, n_frames, frame_times_rel):
    lines = []
    for x in ctx["lines"] if ctx else []:
        tag = {"before": "BEFORE", "in": "IN WINDOW", "after": "AFTER"}[x["zone"]]
        lines.append(f"[{tag} {x['start']:.0f}s] {x['text']}")
    tr = "\n".join(lines) if lines else "(no transcript available)"
    fr = (f"{n_frames} still frames from inside the candidate window are attached, at seconds {', '.join(str(t) for t in frame_times_rel)} "
          "from the window start. You cannot see motion or hear audio.") if n_frames else "No frames are attached. You cannot see the video."
    return (
        "You are helping a human annotator PRE-FILL a review sheet for a GTA 6 gameplay clip candidate. Your output is an UNVERIFIED suggestion; a human will "
        "watch the clip and decide. Rules: use ONLY what is visible in the attached frames or written in the transcript below. Do not guess what happens "
        "between frames, do not use outside knowledge, do not infer events from keywords. If a field is not supported by the evidence, set its value to null. "
        "For every field give basis ('visual' if it comes from the frames, 'transcript' if from the text, 'both'), a confidence between 0 and 1, and a short "
        "evidence note. Never claim visual evidence if no frames are attached.\n\n"
        f"Candidate window: {seg['start']:.1f}s to {seg['end']:.1f}s ({seg['end'] - seg['start']:.1f} s long).\n{fr}\n"
        "Transcript (may be machine-generated and wrong):\n" + tr + "\n\n" + RUBRIC_TEXT + "\n\n"
               "Return ONLY one valid JSON object. No markdown, no commentary, no code fences.\n"
        "Populate every supported field independently. Never omit a field merely because another field is uncertain. "
        "For the required ratings hook_strength, payoff_strength, standalone_context, and clip_completeness, "
        "provide a 0-10 value when supported by the attached frames or transcript under the evidence rules; otherwise use null.\n"
        "Use null when evidence is insufficient. Do not invent scores or events. "
        "For event_category, return a JSON list containing only valid category values from the rubric, or null if unsupported. "
        "For hook_type, return exactly one valid value from the rubric, or null if unsupported.\n"
        "Every populated field must include value, basis, confidence (0.0-1.0), and a short evidence note.\n"
        '{"fields": {"<field name>": {"value": <number | true/false | string | list | null>, "basis": "transcript|visual|both", "confidence": 0.0, "evidence": "short"}},'
        ' "label": {"value": "Strong|Moderate|Weak|Unclassified", "basis": "transcript|visual|both", "confidence": 0.0, "reason": "short"},'
        ' "uncertainties": ["..."], "needs_human_verification": ["..."]}\n'
        "Use label Unclassified whenever evidence is insufficient. Never output Excellent. "
        "All suggestions remain unverified and must not be treated as human-approved annotations.\n"


    )

class ProviderResult:
    def __init__(self, ok, text="", error="", model=""):
        self.ok, self.text, self.error, self.model = ok, text, error, model


def _b64(path):
    return base64.b64encode(Path(path).read_bytes()).decode("ascii")


def _http_post(url, payload, headers, timeout):
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _safe_call(fn):
    try:
        return fn()
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", "replace")[:2000]
        except Exception:
            pass
        return ProviderResult(False, error=f"http_{e.code}: {body}")
    except urllib.error.URLError as e:
        return ProviderResult(False, error=f"provider_unavailable: {e.reason}")
    except (socket.timeout, TimeoutError):
        return ProviderResult(False, error="provider_timeout")
    except (json.JSONDecodeError, KeyError, IndexError, TypeError) as e:
        return ProviderResult(False, error=f"unexpected_provider_response: {type(e).__name__}")


class NoneProvider:
    name, model = "none", ""
    calls_ai = False


class PackProvider:
    name, model = "pack", ""
    calls_ai = False


class OllamaProvider:
    name, calls_ai = "ollama", True

    def __init__(self, base_url, model, timeout=900, num_ctx=4096):
        if not model:
            raise ValueError("--model is required for the ollama provider (a vision-capable model you have pulled)")
        self.base, self.model, self.timeout, self.num_ctx = base_url.rstrip("/"), model, timeout, num_ctx

    def analyze(self, prompt, images):
        def go():
            payload = {"model": self.model, "stream": False, "format": "json", "options": {"temperature": 0, "num_ctx": self.num_ctx},
                       "messages": [{"role": "user", "content": prompt, "images": [_b64(p) for p in images]}]}
            resp = _http_post(self.base + "/api/chat", payload, {}, self.timeout)
            return ProviderResult(True, text=resp["message"]["content"], model=self.model)
        return _safe_call(go)


class GeminiNativeProvider:
    name, calls_ai = "gemini_native", True

    def __init__(self, model, api_key_env="GEMINI_API_KEY", timeout=900):
        if not model:
            raise ValueError("--model is required for the gemini_native provider")
        self.model = model
        self.timeout = timeout
        self.key = os.environ.get(api_key_env, "")
        if not self.key:
            raise ValueError(f"environment variable {api_key_env} is empty; set it locally")

    def analyze(self, prompt, images):
        def go():
            parts = [{"text": prompt}]
            for p in images:
                parts.append({
                    "inlineData": {
                        "mimeType": "image/jpeg",
                        "data": _b64(p)
                    }
                })

            payload = {
                "contents": [{"parts": parts}],
                "generationConfig": {
                    "temperature": 0,
                    "responseMimeType": "application/json"
                }
            }

            headers = {
                "x-goog-api-key": self.key,
                "Content-Type": "application/json"
            }

            url = "https://generativelanguage.googleapis.com/v1beta/models/" + self.model + ":generateContent"
            resp = _http_post(url, payload, headers, self.timeout)

            text = "".join(
                part.get("text", "")
                for part in resp["candidates"][0]["content"]["parts"]
                if "text" in part
            )

            return ProviderResult(True, text=text, model=self.model)

        return _safe_call(go)

def make_provider(name, args, cfg=None):
    cfg = cfg or {}
    pc = (cfg.get("providers") or {}).get(name, {})
    if name == "none":
        return NoneProvider()
    if name == "pack":
        return PackProvider()
    if name == "ollama":
        return OllamaProvider(args.base_url or pc.get("base_url", "http://127.0.0.1:11434"), args.model or pc.get("model", ""),
                              pc.get("timeout_seconds", 900), pc.get("num_ctx", 4096))
    if name == "openai_compat":
        return OpenAICompatProvider(args.base_url or pc.get("base_url", "http://127.0.0.1:1234/v1"), args.model or pc.get("model", ""),
                                    args.api_key_env or pc.get("api_key_env", ""), pc.get("timeout_seconds", 900), bool(pc.get("json_mode", False)))
    if name == "gemini_native":
        return GeminiNativeProvider(args.model or pc.get("model", ""),
                                    args.api_key_env or pc.get("api_key_env", "GEMINI_API_KEY"),
                                    pc.get("timeout_seconds", 900))
    raise ValueError(f"unknown provider {name!r}; use none, pack, ollama, openai_compat or gemini_native")


# ------------------------------------------------------------------ parsing + normalization (the guardrails)
def parse_json_text(txt):
    t = (txt or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.I)
    a, b = t.find("{"), t.rfind("}")
    if a < 0 or b <= a:
        raise ValueError("no JSON object found in the model output")
    obj = json.loads(t[a:b + 1])
    if not isinstance(obj, dict):
        raise ValueError("model output is not a JSON object")
    return obj


def _num(x):
    if isinstance(x, bool):
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def normalize(parsed, ev, policy):
    """parsed = model JSON; ev = {frames_count, has_transcript}. Returns accepted/withheld/label structures. Never trusts the model."""
    out = {"accepted": {}, "withheld": {}, "label": {"model_suggested": None, "final": "", "confidence": None, "reason": "", "policy_notes": []},
           "uncertainties": [str(u)[:2000] for u in (parsed.get("uncertainties") or [])[:10]] if isinstance(parsed.get("uncertainties"), list) else [],
           "model_needs_human": [str(u)[:2000] for u in (parsed.get("needs_human_verification") or [])[:10]] if isinstance(parsed.get("needs_human_verification"), list) else []}
    fields = parsed.get("fields") if isinstance(parsed.get("fields"), dict) else {}
    never = set(policy["never_fill_fields"])
    spec_fields, text_fields = set(policy["speculative_fields"]), set(policy["text_fields"])
    for name, spec in fields.items():
        if name not in AI_ALLOWED:
            out["withheld"][name] = "unknown_field"
            continue
        if not isinstance(spec, dict):
            out["withheld"][name] = "malformed_entry"
            continue
        val, basis, conf = spec.get("value"), spec.get("basis"), _num(spec.get("confidence"))
        if val is None:
            out["withheld"][name] = "model_returned_null"
            continue
        if name in never:
            out["withheld"][name] = "policy_never_fill"
            continue
        if basis not in BASES:
            out["withheld"][name] = "invalid_or_missing_basis"
            continue
        if basis in ("visual", "both") and ev["frames_count"] == 0:
            out["withheld"][name] = "visual_basis_claimed_without_frames"
            continue
        if basis in ("transcript", "both") and not ev["has_transcript"]:
            out["withheld"][name] = "transcript_basis_claimed_without_transcript"
            continue
        if basis == "transcript":
            if name not in policy["transcript_only_allowed_fields"]:
                out["withheld"][name] = "transcript_only_evidence_not_allowed_for_this_field"
                continue
            if conf is not None:
                conf = min(conf, policy["transcript_only_confidence_cap"])
        if conf is None or not (0.0 <= conf <= 1.0):
            out["withheld"][name] = "missing_or_invalid_confidence"
            continue
        if name in RATING_AI:
            x = _num(val)
            if x is None or not (0 <= x <= 10):
                out["withheld"][name] = "rating_not_a_number_0_to_10"
                continue
            v = int(round(x))
        elif name in BOOL_AI:
            if not isinstance(val, bool):
                out["withheld"][name] = "boolean_expected"
                continue
            v = val
        elif name == "hook_type":
            v = str(val).strip().lower()
            if v not in V.HOOKS:
                out["withheld"][name] = "unknown_hook_type"
                continue
        elif name == "event_category":
            lst = val if isinstance(val, list) else [val]
            v = [str(c).strip().lower() for c in lst if str(c).strip().lower() in V.CATS]
            if not v:
                out["withheld"][name] = "no_valid_event_category"
                continue
        else:
            v = str(val).strip()[:2000]
            if not v:
                out["withheld"][name] = "empty_text"
                continue
        if conf < policy["min_field_confidence"]:
            out["withheld"][name] = f"below_min_confidence_{policy['min_field_confidence']}"
            continue
        prefill = True
        if name in spec_fields and not policy["prefill_speculative_fields"]:
            prefill = False
        if name in text_fields and not policy["prefill_text_fields"]:
            prefill = False
        out["accepted"][name] = {"value": v, "basis": basis, "confidence": round(conf, 3), "evidence": str(spec.get("evidence", ""))[:2000], "prefill": prefill}
    # label
    lab = parsed.get("label") if isinstance(parsed.get("label"), dict) else {}
    sug = str(lab.get("value", "")).strip().capitalize() if lab.get("value") is not None else None
    lc = _num(lab.get("confidence"))
    notes = out["label"]["policy_notes"]
    out["label"]["model_suggested"], out["label"]["confidence"], out["label"]["reason"] = sug, lc, str(lab.get("reason", ""))[:2000]
    if sug not in V.LABELS + ["Unclassified"]:
        notes.append("no_valid_label_from_model")
    else:
        eligible = sug != "Unclassified"
        if not eligible:
            notes.append("model_says_unclassified")
        if policy["require_frames_for_label"] and ev["frames_count"] < policy["min_frames_for_label"]:
            eligible = False
            notes.append("too_few_frames_for_a_quality_label")
        if policy["require_transcript_for_label"] and not ev["has_transcript"]:
            eligible = False
            notes.append("no_transcript_for_a_quality_label")
        if lc is None or lc < policy["min_label_confidence"]:
            eligible = False
            notes.append("label_confidence_below_threshold")
        missing = [r for r in V.REQUIRED if r not in out["accepted"] or not out["accepted"][r]["prefill"]]
        if eligible and missing:
            eligible = False
            notes.append("required_ratings_not_supported:" + ",".join(missing))
        if eligible:
            cap = policy["max_ai_label"]
            if V.LABELS.index(sug) > V.LABELS.index(cap):
                notes.append(f"capped_from_{sug}_to_{cap}")
                sug = cap
            out["label"]["final"] = sug
    return out


def fmt_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, list):
        return "|".join(v)
    return str(v)


def apply_to_row(row, norm):
    """Fill BLANK cells only. Returns the list of filled field names. Human-owned/never-fill columns are never touched."""
    filled = []
    for name, a in norm["accepted"].items():
        if not a["prefill"] or (row.get(name) or "").strip():
            continue
        row[name] = fmt_value(a["value"])
        filled.append(name)
    lab = norm["label"]["final"]
    if lab and not (row.get("clip_quality_label") or "").strip():
        row["clip_quality_label"] = lab
        filled.append("clip_quality_label")
    return filled


def evidence_basis(ev):
    t, f = ev["has_transcript"], ev["frames_count"] > 0
    return "transcript+visual" if (t and f) else "visual_only" if f else "transcript_only" if t else "none"


# ------------------------------------------------------------------ one candidate
class Ctx:
    def __init__(self, args, policy, provider, backend, registry, run_id, provider_cfg=None):
        self.args, self.policy, self.provider, self.backend, self.registry, self.run_id = args, policy, provider, backend, registry, run_id
        self.provider_cfg = provider_cfg or {}


def _resolve(row, ctx):
    key = row.get("source_video_id", "")
    reg = ctx.registry.get(key, {})
    a = ctx.args
    use_override = bool(getattr(a, "key", None) in (None, "", key))
    vpath = (a.video if (use_override and getattr(a, "video", None)) else None) or (row.get("video_file") or "").strip() or reg.get("video_file", "")
    tpath = a.transcript if (use_override and getattr(a, "transcript", None)) else None
    dur = _num(reg.get("duration_seconds"))
    return key, reg, vpath, tpath, dur


def process_candidate(row, ctx):
    pol, fcfg = ctx.policy, ctx.policy["frames"]
    seg = row["segment_id"]
    start, end = float(row["start_seconds"]), float(row["end_seconds"])
    key, reg, vpath, tpath, dur = _resolve(row, ctx)
    rec = {"segment_id": seg, "run_id": ctx.run_id, "provider": ctx.provider.name, "model": getattr(ctx.provider, "model", ""), "status": "", "error": "",
           "created_at_utc": L.now(), "evidence": {}, "context": {}, "ai": {}, "raw_response": ""}
    video_ok = bool(vpath) and Path(vpath).exists()
    if video_ok and not dur:
        dur = video_duration(vpath)
    cues, tsrc, terr = load_cues(key, reg, tpath)
    ctxt = transcript_context(cues, start, end, fcfg["context_before_seconds"], fcfg["context_after_seconds"], fcfg["max_transcript_chars"]) if cues else None
    frames, times, ferr = [], [], ""
    n_frames = int(getattr(ctx.args, "frames", None) if getattr(ctx.args, "frames", None) is not None else fcfg["count"])
    if video_ok and n_frames > 0 and ctx.backend is not None:
        times = frame_times(start, end, n_frames)
        fdir = L.WORK / "frames" / seg
        fdir.mkdir(parents=True, exist_ok=True)
        try:
            for old in fdir.glob("f*.jpg"):
                old.unlink()
            frames = ctx.backend.extract(vpath, times, fdir, fcfg["width"], fcfg["jpeg_quality"])
        except Exception as e:
            ferr = f"{type(e).__name__}: {e}"
            frames = []
    elif video_ok and n_frames > 0 and ctx.backend is None:
        ferr = "no frame backend installed (pip install av pillow, or put ffmpeg on PATH)"
    rec["evidence"] = {"video_path": vpath or "", "video_found": video_ok, "frames": [str(Path(p)) for p in frames], "frame_times": times,
                       "frame_backend": getattr(ctx.backend, "name", "none"), "frame_error": ferr, "transcript_source": tsrc, "transcript_error": terr,
                       "has_transcript": cues is not None and len(cues) > 0, "transcript_lines_in_window": len([x for x in (ctxt or {"lines": []})["lines"] if x["zone"] == "in"]),
                       "timing_flags": timing_flags(cues, dur, start, end) + ([] if video_ok else ["video_file_not_found"]), "duration_seconds": dur}
    rec["context"] = ctxt or {}
    ev = {"frames_count": len(frames), "has_transcript": rec["evidence"]["has_transcript"]}
    name = ctx.provider.name
    if name == "none":
        rec["status"] = "NO_AI_ANALYSIS"
        return rec
    if ev["frames_count"] == 0 and not ev["has_transcript"]:
        rec["status"] = "NO_EVIDENCE"
        return rec
    rel_times = [round(t - start, 1) for t in times[:len(frames)]]
    prompt = build_prompt({"start": start, "end": end}, dur, ctxt, len(frames), rel_times)
    rec["prompt_sha256"] = hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:16]
    if name == "pack":
        pdir = Path(getattr(ctx.args, "pack_dir", None) or (L.WORK / "ai_packs" / Path(ctx.args.batch).stem)) / seg
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / "prompt.txt").write_text(prompt, encoding="utf-8")
        for p in frames:
            shutil.copy2(p, pdir / Path(p).name)
        rec["status"] = "PACK_EXPORTED"
        rec["evidence"]["pack_dir"] = str(pdir)
        return rec
    res = ctx.provider.analyze(prompt, frames)
    if not res.ok:
        rec["status"], rec["error"] = "ERROR:provider", res.error
        return rec
    rec["raw_response"] = res.text[:6000]
    return finish_with_response(rec, res.text, ev, pol)


def finish_with_response(rec, text, ev, pol):
    try:
        parsed = parse_json_text(text)
    except (ValueError, json.JSONDecodeError) as e:
        rec["status"], rec["error"] = "ERROR:invalid_ai_output", f"{type(e).__name__}: {e}"
        return rec
    rec["ai"] = normalize(parsed, ev, pol)
    rec["status"] = "AI_UNVERIFIED"
    return rec


# ------------------------------------------------------------------ details store + derived CSV
def load_details(path):
    d = {}
    p = Path(path)
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                d[r["segment_id"]] = r                       # last record wins
    return d


def append_detail(path, rec):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def build_rows(header, rows, details, policy):
    """Deterministically derive the pre-annotated rows from original rows + stored details. Original cells are preserved; only blank cells can be filled."""
    out_header = list(header) + [c for c in AI_COLS if c not in header]
    out = []
    for r in rows:
        n = dict(r)
        for c in AI_COLS:
            n.setdefault(c, "")
        d = details.get(r.get("segment_id"))
        if d is None:
            out.append(n)
            continue
        n["ai_status"], n["ai_provider"], n["ai_model"], n["ai_run_id"] = d["status"], d["provider"], d.get("model", ""), d["run_id"]
        if d["status"] == "SKIPPED_ALREADY_ANNOTATED":
            out.append(n)
            continue
        ev = d.get("evidence", {})
        n["ai_evidence_basis"] = evidence_basis({"has_transcript": ev.get("has_transcript", False), "frames_count": len(ev.get("frames", []))})
        ai = d.get("ai") or {}
        if ai:
            filled = apply_to_row(n, ai)
            lab = ai["label"]
            n["ai_suggested_label"] = lab["final"]
            confs = [a["confidence"] for k, a in ai["accepted"].items() if k in filled]
            n["ai_overall_confidence"] = ("%.2f" % lab["confidence"]) if (lab["final"] and lab["confidence"] is not None) else (("%.2f" % (sum(confs) / len(confs))) if confs else "")
            n["ai_fields_filled"] = "|".join(filled)
            n["ai_fields_withheld"] = "|".join(f"{k}:{v}" for k, v in ai["withheld"].items())
            n["ai_rationale"] = (lab["reason"] or "")[:2000] + ((" | policy: " + ",".join(lab["policy_notes"])) if lab["policy_notes"] else "")
            need = ["ALL prefilled values are unverified AI suggestions - watch the clip"] + (["label"] if lab["final"] else []) + \
                   [f"withheld:{k}" for k in ai["withheld"]] + [f"timing:{t}" for t in ev.get("timing_flags", [])] + ai.get("model_needs_human", [])
            n["ai_needs_human_verification"] = " ; ".join(need)[:600]
        else:
            n["ai_needs_human_verification"] = " ; ".join((["watch the clip and annotate from scratch"] if d["status"] in ("NO_AI_ANALYSIS", "PACK_EXPORTED", "NO_EVIDENCE") else []) +
                                                          [f"timing:{t}" for t in ev.get("timing_flags", [])] + ([d["error"]] if d.get("error") else []))[:600]
            if d.get("error"):
                n["ai_status"] = d["status"] + ":" + d["error"][:120]
        out.append(n)
    return out_header, out

