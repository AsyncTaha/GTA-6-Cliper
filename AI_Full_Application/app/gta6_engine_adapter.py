"""GTA 6 Clipping Engine Adapter.

Integrates the multimodal GTA 6 pre-annotation, rubric scoring, and 24-factor ranking
system from GTA6_Local_Annotation_Workspace directly into AI_Full_Application.
Reuses the original engine cleanly without duplicating or modifying the workspace.
"""

import ast
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Locate workspace scripts directory
APP_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = APP_DIR.parent.parent
WORKSPACE_SCRIPTS = PROJECT_ROOT / "GTA6_Local_Annotation_Workspace" / "GTA6_Local_Annotation_Workspace" / "scripts"
WORKSPACE_CONFIG = PROJECT_ROOT / "GTA6_Local_Annotation_Workspace" / "GTA6_Local_Annotation_Workspace" / "config"

if not WORKSPACE_SCRIPTS.exists():
    alt_scripts = PROJECT_ROOT / "GTA6_Local_Annotation_Workspace" / "scripts"
    if alt_scripts.exists():
        WORKSPACE_SCRIPTS = alt_scripts
        WORKSPACE_CONFIG = PROJECT_ROOT / "GTA6_Local_Annotation_Workspace" / "config"

if str(WORKSPACE_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_SCRIPTS))

try:
    import preann_lib as P
    import wslib as L
    WS_ENGINE_AVAILABLE = True
    _IMPORT_ERROR = ""
except ImportError as e:
    WS_ENGINE_AVAILABLE = False
    _IMPORT_ERROR = str(e)


_FALLBACK_WEIGHTS: Dict[str, float] = {
    "hook_strength": 1.5,
    "action": 1.2,
    "chaos": 1.0,
    "surprise": 1.0,
    "humor": 0.8,
    "suspense": 1.0,
    "emotional_reaction": 1.0,
    "visual_interest": 0.8,
    "unpredictability": 1.0,
    "replay_potential": 1.3,
    "shareability": 1.3,
    "story_clarity": 1.2,
    "standalone_context": 1.0,
    "retention_potential": 1.3,
    "payoff_strength": 1.4,
    "clip_completeness": 1.3,
    "ending_quality": 1.0,
    "event_intensity": 1.2,
    "understandable_without_full_video": 1.0,
    "strong_beginning": 0.8,
    "satisfying_payoff": 1.2,
    "suitable_for_15_60s_short": 0.8,
    "has_natural_cut_point": 0.8,
    "ending_encourages_replay": 0.8,
}

_FALLBACK_BOOLEAN_FIELDS = {
    "understandable_without_full_video",
    "strong_beginning",
    "satisfying_payoff",
    "suitable_for_15_60s_short",
    "has_natural_cut_point",
    "ending_encourages_replay",
}


def _load_rank_candidates_spec() -> Tuple[Dict[str, float], set]:
    """Load WEIGHTS and boolean fields directly from rank_candidates.py AST without executing its top-level script."""
    rc_path = WORKSPACE_SCRIPTS / "rank_candidates.py"
    if not rc_path.exists():
        return dict(_FALLBACK_WEIGHTS), set(_FALLBACK_BOOLEAN_FIELDS)

    try:
        tree = ast.parse(rc_path.read_text(encoding="utf-8"))
        weights = None
        bool_fields = None

        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id == "WEIGHTS":
                        weights = ast.literal_eval(node.value)
            elif isinstance(node, ast.Compare):
                # Match: if field in ("understandable_without_full_video", ...)
                if (
                    isinstance(node.left, ast.Name)
                    and node.left.id == "field"
                    and len(node.ops) == 1
                    and isinstance(node.ops[0], ast.In)
                    and len(node.comparators) == 1
                    and isinstance(node.comparators[0], ast.Tuple)
                ):
                    vals = ast.literal_eval(node.comparators[0])
                    if isinstance(vals, tuple) and "understandable_without_full_video" in vals:
                        bool_fields = set(vals)

        if isinstance(weights, dict) and weights:
            return weights, (bool_fields or set(_FALLBACK_BOOLEAN_FIELDS))
    except Exception:
        pass

    return dict(_FALLBACK_WEIGHTS), set(_FALLBACK_BOOLEAN_FIELDS)


WEIGHTS, BOOLEAN_FIELDS = _load_rank_candidates_spec()


def sanitize_error(message: str, secret: Optional[str] = None) -> str:
    """Ensure API keys or secrets never leak into logs, JSON, or UI responses."""
    cleaned = str(message or "")
    if secret:
        cleaned = cleaned.replace(secret, "[REDACTED]")
    env_key = os.environ.get("GEMINI_API_KEY", "")
    if env_key:
        cleaned = cleaned.replace(env_key, "[REDACTED]")
    return cleaned


def compute_video_fingerprint(video_path: str) -> str:
    """Compute a fast, stable video fingerprint using file size + head/tail 64KB chunks."""
    p = Path(video_path)
    if not p.exists():
        return hashlib.sha1(str(video_path).encode("utf-8")).hexdigest()[:12]
    size = p.stat().st_size
    h = hashlib.sha1()
    h.update(str(size).encode("utf-8"))
    chunk_size = 65536
    try:
        with open(p, "rb") as f:
            h.update(f.read(chunk_size))
            if size > chunk_size:
                f.seek(max(0, size - chunk_size))
                h.update(f.read(chunk_size))
    except Exception:
        h.update(p.name.encode("utf-8"))
    return h.hexdigest()[:12]


if WS_ENGINE_AVAILABLE:
    class _ScopedGeminiNativeProvider(P.GeminiNativeProvider):
        """Thread-safe GeminiNativeProvider subclass that accepts an explicit API key without mutating os.environ."""

        def __init__(self, model: str, api_key: str, timeout: int = 900):
            if not model:
                raise ValueError("model is required for GeminiNativeProvider")
            if not api_key:
                raise ValueError("Gemini API key is empty")
            self.model = model
            self.timeout = timeout
            self.key = api_key


class GTA6EngineAdapter:
    """Clean adapter for the GTA 6 Multimodal Vision Pre-annotation and Ranking Engine."""

    def __init__(self, cache_file: Optional[Path] = None):
        self.available = WS_ENGINE_AVAILABLE
        self.import_error = _IMPORT_ERROR
        self.policy = None
        self.provider_config: Dict[str, Any] = {}
        self.default_model = "gemini-3.5-flash-lite"
        self.backend = None
        self.cache_file = cache_file or (APP_DIR.parent / "output" / "temp" / "gta6_eval_cache.json")
        self.cache: Dict[str, Any] = {}

        if self.available:
            self._init_workspace_engine()
            self._load_cache()

    def _init_workspace_engine(self):
        """Loads configuration and picks frame extraction backend."""
        policy_path = WORKSPACE_CONFIG / "preannotate_policy.json"
        if policy_path.exists():
            self.policy = P.load_policy(policy_path)
        else:
            self.policy = P.DEFAULT_POLICY

        prov_path = WORKSPACE_CONFIG / "ai_providers.json"
        if prov_path.exists():
            try:
                self.provider_config = json.loads(prov_path.read_text(encoding="utf-8"))
                gem_cfg = (self.provider_config.get("providers") or {}).get("gemini_native", {})
                if gem_cfg.get("model"):
                    self.default_model = gem_cfg["model"]
            except Exception:
                pass

        try:
            self.backend = P.pick_backend("auto")
        except Exception:
            self.backend = None

    def _load_cache(self):
        """Loads persistent candidate evaluation cache and safely migrates legacy dwitch keys."""
        if self.cache_file.exists():
            try:
                self.cache = json.loads(self.cache_file.read_text(encoding="utf-8"))
            except Exception:
                self.cache = {}

        # Normalize any cache entry whose video_fingerprint was previously shadowed by a frame path
        if self.cache:
            fp_fix = False
            fp_key_rx = re.compile(r"_([0-9a-f]{12})_\d+\.\d+_\d+\.\d+$")
            for ck_item, val in self.cache.items():
                if isinstance(val, dict):
                    cur_fp = str(val.get("video_fingerprint") or "")
                    if "\\" in cur_fp or "/" in cur_fp or not cur_fp:
                        m_fp = fp_key_rx.search(ck_item)
                        if m_fp:
                            val["video_fingerprint"] = m_fp.group(1)
                            fp_fix = True
            if fp_fix:
                self._save_cache()

        # Safely migrate legacy un-fingerprinted dwitch_3gxk0n64_<start>_<end> keys
        # exclusively to the fingerprint of the original dwitch_3gxk0n64.mp4 file.
        default_vid = APP_DIR.parent / "dwitch_3gxk0n64.mp4"
        if self.cache and default_vid.exists():
            orig_fp = compute_video_fingerprint(str(default_vid))
            legacy_rx = re.compile(r"^dwitch_3gxk0n64_(\d+\.\d+)_(\d+\.\d+)$")
            migrated = False
            for old_key in list(self.cache.keys()):
                m = legacy_rx.match(old_key)
                if m:
                    new_key = f"dwitch_3gxk0n64_{orig_fp}_{m.group(1)}_{m.group(2)}"
                    val = self.cache.pop(old_key)
                    val["video_fingerprint"] = orig_fp
                    if new_key not in self.cache:
                        self.cache[new_key] = val
                    migrated = True
            if migrated:
                self._save_cache()

    def _save_cache(self):
        """Persists evaluation cache."""
        try:
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            self.cache_file.write_text(json.dumps(self.cache, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _cache_key(self, video_path: str, start_sec: float, end_sec: float, fingerprint: Optional[str] = None) -> str:
        stem = Path(video_path).stem
        fp = fingerprint or compute_video_fingerprint(video_path)
        return f"{stem}_{fp}_{start_sec:.1f}_{end_sec:.1f}"

    def extract_frames(self, video_path: str, start_sec: float, end_sec: float, out_dir: Path) -> List[str]:
        """Extracts candidate frames using the workspace's configured backend."""
        out_dir.mkdir(parents=True, exist_ok=True)
        frame_count = self.policy["frames"]["count"] if self.policy else 4
        width = self.policy["frames"]["width"] if self.policy else 448
        quality = self.policy["frames"]["jpeg_quality"] if self.policy else 80

        times = P.frame_times(start_sec, end_sec, frame_count)
        if self.backend:
            return self.backend.extract(video_path, times, out_dir, width, quality)

        # Fallback to direct ffmpeg subprocess if backend is None
        import subprocess
        out_frames = []
        for i, t in enumerate(times, 1):
            p = out_dir / f"f{i}_{t:.1f}s.jpg"
            cmd = [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-ss", str(t), "-i", str(video_path), "-frames:v", "1",
                "-vf", f"scale='min({width},iw)':-2", "-q:v", "4", str(p)
            ]
            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode == 0 and p.exists():
                out_frames.append(str(p))
        return out_frames

    def build_transcript_context(self, transcript_segments: List[Dict], start_sec: float, end_sec: float) -> Dict:
        """Adapts Whisper segments to workspace transcript context."""
        cues = []
        for seg in transcript_segments:
            s = float(seg.get("start", 0))
            e = float(seg.get("end", s + 2))
            cues.append({
                "start": s,
                "duration": max(e - s, 0.5),
                "text": seg.get("text", "").strip()
            })

        pre = self.policy["frames"].get("context_before_seconds", 10) if self.policy else 10
        post = self.policy["frames"].get("context_after_seconds", 10) if self.policy else 10
        max_chars = self.policy["frames"].get("max_transcript_chars", 1800) if self.policy else 1800

        return P.transcript_context(cues, start_sec, end_sec, pre, post, max_chars)

    def calculate_24_factor_score(self, fields: Dict[str, Any]) -> Tuple[float, float, float, Dict[str, float]]:
        """Calculates exact 24-weight composite viral score with completeness factor from rank_candidates.py.

        Returns: (adjusted_score_0_to_10, raw_score_0_to_10, completeness_pct, metric_scores)
        """
        weighted_total = 0.0
        weight_used = 0.0
        available = 0
        metric_scores: Dict[str, float] = {}

        for field, weight in WEIGHTS.items():
            field_data = fields.get(field)
            raw = None
            if isinstance(field_data, dict):
                raw = field_data.get("value")
            elif field_data is not None:
                raw = field_data

            if raw is None:
                continue

            if field in BOOLEAN_FIELDS:
                if isinstance(raw, bool):
                    val = 10.0 if raw else 0.0
                else:
                    try:
                        val = 10.0 if float(raw) >= 1.0 else 0.0
                    except (ValueError, TypeError):
                        continue
            else:
                try:
                    val = float(raw)
                except (ValueError, TypeError):
                    continue

            val = max(0.0, min(10.0, val))
            metric_scores[field] = val
            weighted_total += val * weight
            weight_used += weight
            available += 1

        if weight_used > 0:
            score = weighted_total / weight_used
            completeness = available / len(WEIGHTS)
            adjusted_score = score * (0.85 + 0.15 * completeness)
        else:
            score = 0.0
            completeness = 0.0
            adjusted_score = 0.0

        return round(adjusted_score, 2), round(score, 2), round(completeness * 100.0, 1), metric_scores

    @staticmethod
    def score_to_virality_pct(adjusted_score: float) -> float:
        """Converts genuine 0-10 rubric score directly to 0-100 scale without clamping distortion."""
        return round(min(100.0, max(0.0, adjusted_score * 10.0)), 1)

    def evaluate_candidate(
        self,
        video_path: str,
        start_sec: float,
        end_sec: float,
        transcript_segments: List[Dict],
        gemini_api_key: Optional[str] = None,
        job_id: str = "default",
        candidate_idx: int = 0,
        model_name: Optional[str] = None,
        force_refresh: bool = False,
        timeout_seconds: int = 180,
    ) -> Dict[str, Any]:
        """Runs multimodal Gemini evaluation on a candidate window.

        Extracts frames, formats transcript context, calls Gemini Native, normalizes
        with workspace policy, and calculates the exact 24-weight score.
        """
        if not self.available:
            return {
                "evaluation_mode": "heuristic_fallback",
                "is_gemini_evaluated": False,
                "error": f"Workspace engine unavailable: {self.import_error}",
                "score_0_to_10": 0.0,
                "virality_score": 0.0,
                "ai_rationale": f"GTA 6 Workspace engine unavailable ({self.import_error}). Scored with local heuristics.",
                "ai_label": "Unclassified",
                "metrics": {},
                "from_cache": False,
            }

        fp = compute_video_fingerprint(video_path)
        ck = self._cache_key(video_path, start_sec, end_sec, fingerprint=fp)
        if not force_refresh and ck in self.cache:
            cached = dict(self.cache[ck])
            # Re-derive exact score_0_to_10 and virality_score from cached metrics to ensure consistency
            if cached.get("is_gemini_evaluated") and cached.get("metrics"):
                adj, raw_s, comp, _ = self.calculate_24_factor_score(cached["metrics"])
                cached["score_0_to_10"] = adj
                cached["raw_score_0_to_10"] = raw_s
                cached["rating_completeness_pct"] = comp
                cached["virality_score"] = self.score_to_virality_pct(adj)
            cached["video_fingerprint"] = fp
            cached["from_cache"] = True
            return cached

        api_key = gemini_api_key or os.environ.get("GEMINI_API_KEY", "")
        if not api_key:
            return {
                "evaluation_mode": "heuristic_fallback",
                "is_gemini_evaluated": False,
                "error": "No Gemini API key provided. Set GEMINI_API_KEY or enter a key in the UI.",
                "score_0_to_10": 0.0,
                "virality_score": 0.0,
                "ai_rationale": "Gemini AI analysis skipped (no API key). Scored with local audio/motion heuristics.",
                "ai_label": "Unclassified",
                "metrics": {},
                "from_cache": False,
            }

        frames_dir = APP_DIR.parent / "output" / "temp" / f"gta6_frames_{job_id}_{candidate_idx}"
        try:
            frame_paths = self.extract_frames(video_path, start_sec, end_sec, frames_dir)
        except Exception as e:
            err = sanitize_error(f"Frame extraction error: {e}", api_key)
            return {
                "evaluation_mode": "heuristic_fallback",
                "is_gemini_evaluated": False,
                "error": err,
                "score_0_to_10": 0.0,
                "virality_score": 0.0,
                "ai_rationale": f"{err}. Scored with local heuristics.",
                "ai_label": "Unclassified",
                "metrics": {},
                "from_cache": False,
            }

        ctx = self.build_transcript_context(transcript_segments, start_sec, end_sec)
        seg = {"start": start_sec, "end": end_sec}
        span = max(end_sec - start_sec, 0.5)
        times_rel = [round(0.05 + 0.90 * i / max(len(frame_paths) - 1, 1) * span, 1) for i in range(len(frame_paths))]
        prompt = P.build_prompt(seg, end_sec - start_sec, ctx, len(frame_paths), times_rel)

        target_model = model_name or self.default_model
        provider = _ScopedGeminiNativeProvider(model=target_model, api_key=api_key, timeout=timeout_seconds)

        res = provider.analyze(prompt, frame_paths)
        # Brief single retry on transient rate-limit / service unavailable errors (skip retry on explicit short timeout tests)
        if not res.ok and timeout_seconds >= 10 and any(code in (res.error or "") for code in ("http_429", "http_503", "provider_timeout")):
            time.sleep(3.0)
            res = provider.analyze(prompt, frame_paths)

        # Clean up temporary extracted frames
        try:
            for frame_fp in frame_paths:
                if Path(frame_fp).exists():
                    os.remove(frame_fp)
            if frames_dir.exists():
                os.rmdir(frames_dir)
        except Exception:
            pass

        if not res.ok:
            safe_err = sanitize_error(f"Gemini API error ({res.error})", api_key)
            return {
                "evaluation_mode": "heuristic_fallback",
                "is_gemini_evaluated": False,
                "error": safe_err,
                "score_0_to_10": 0.0,
                "virality_score": 0.0,
                "ai_rationale": f"{safe_err}. Fallback to local heuristics.",
                "ai_label": "Unclassified",
                "metrics": {},
                "from_cache": False,
            }

        try:
            parsed = P.parse_json_text(res.text)
            ev = {"frames_count": len(frame_paths), "has_transcript": bool(ctx.get("lines"))}
            norm = P.normalize(parsed, ev, self.policy)
        except Exception as e:
            safe_err = sanitize_error(f"Failed to parse Gemini response: {e}", api_key)
            return {
                "evaluation_mode": "heuristic_fallback",
                "is_gemini_evaluated": False,
                "error": safe_err,
                "score_0_to_10": 0.0,
                "virality_score": 0.0,
                "ai_rationale": f"{safe_err}. Fallback to local heuristics.",
                "ai_label": "Unclassified",
                "metrics": {},
                "from_cache": False,
            }

        accepted_fields = norm.get("accepted", {})
        adj_score, raw_score, completeness, metric_scores = self.calculate_24_factor_score(accepted_fields)

        label_info = norm.get("label", {})
        ai_rationale = (
            label_info.get("reason")
            or parsed.get("rationale")
            or parsed.get("summary")
            or "Evaluated by Gemini Vision using the GTA 6 rubric."
        )

        main_event_data = accepted_fields.get("main_event")
        main_event = ""
        if isinstance(main_event_data, dict):
            main_event = main_event_data.get("value") or ""
        elif main_event_data:
            main_event = str(main_event_data)

        virality_pct = self.score_to_virality_pct(adj_score)

        result = {
            "evaluation_mode": "gemini_multimodal_vision",
            "is_gemini_evaluated": True,
            "model": target_model,
            "video_fingerprint": fp,
            "frames_count": len(frame_paths),
            "transcript_lines_count": len(ctx.get("lines", [])),
            "score_0_to_10": adj_score,
            "raw_score_0_to_10": raw_score,
            "rating_completeness_pct": completeness,
            "virality_score": virality_pct,
            "ai_label": label_info.get("final") or label_info.get("model_suggested") or "Unclassified",
            "ai_rationale": ai_rationale,
            "main_event": main_event,
            "metrics": metric_scores,
            "uncertainties": norm.get("uncertainties", []),
            "from_cache": False,
        }

        self.cache[ck] = result
        self._save_cache()
        return result
