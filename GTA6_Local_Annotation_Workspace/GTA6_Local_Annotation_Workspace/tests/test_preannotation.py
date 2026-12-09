"""Test suite for the AI-assisted pre-annotation pipeline.

Run from the workspace folder:   python -m unittest discover -s tests -v

IMPORTANT: every video, transcript and model answer used here is SYNTHETIC (generated test patterns and scripted stub servers on 127.0.0.1).
No real GTA 6 footage is analysed and no real AI model is run. The tests verify the pipeline's behaviour (preservation, guardrails, error handling),
not the quality of any AI's judgments. Tests that need optional packages (PyAV/Pillow, ffmpeg, OpenCV) are skipped when those are missing."""
import ast, csv, hashlib, http.server, json, os, shutil, subprocess, sys, tempfile, threading, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
WS_REAL = HERE.parent
sys.path.insert(0, str(WS_REAL / "scripts"))
sys.path.insert(0, str(HERE))
import fixtures as FX  # noqa: E402
import preann_lib as P  # noqa: E402  (pure functions only; never writes to the real work folder)
import validate_annotations as V  # noqa: E402

try:
    import resource
except ImportError:  # Windows
    resource = None

HAVE_AV = FX.have_av()
HAVE_FFMPEG = shutil.which("ffmpeg") is not None
try:
    import cv2  # noqa
    HAVE_CV = True
except ImportError:
    HAVE_CV = False


class Stub:
    """Scripted local HTTP server standing in for a model provider (Ollama or OpenAI-compatible)."""

    def __init__(self, responder):
        self.requests, self.responder = [], responder
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                outer.requests.append({"path": self.path, "json": body, "auth": self.headers.get("Authorization")})
                code, obj = outer.responder(body, self.path)
                data = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()

    @property
    def openai(self):
        return f"http://127.0.0.1:{self.port}/v1"

    @property
    def ollama(self):
        return f"http://127.0.0.1:{self.port}"


def wrap(text, path):
    return {"message": {"content": text}} if path.endswith("/api/chat") else {"choices": [{"message": {"content": text}}]}


def good(label="Excellent", label_conf=0.8, basis="both", conf=0.8):
    f = lambda v, b=basis, c=conf: {"value": v, "basis": b, "confidence": c, "evidence": "test evidence"}
    return json.dumps({"fields": {"hook_strength": f(7), "payoff_strength": f(6), "standalone_context": f(7), "clip_completeness": f(6), "humor": f(3), "surprise": f(5),
                                  "replay_potential": f(6, "both", 0.9), "audio_interest": f(8), "time_to_hook_seconds": f(2), "main_event": f("something happens"),
                                  "hook_type": f("crash"), "event_category": f(["car_crashes", "bogus_category"]), "mystery_field": f(5)},
                       "label": {"value": label, "basis": basis, "confidence": label_conf, "reason": "scripted test reason"},
                       "uncertainties": ["scripted uncertainty"], "needs_human_verification": ["scripted: check boundaries"]})


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="preann_tests_"))
        cls.video = cls.tmp / "fixture_video.mp4"
        cls.srt = cls.tmp / "fixture_video.srt"
        cls.have_video = HAVE_AV and FX.make_video(cls.video, seconds=90)
        FX.make_srt(cls.srt, seconds=88)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.ws = FX.make_workspace(self.tmp / f"ws_{self._testMethodName}", self.video if self.have_video else None, self.srt)
        self.batch = self.ws / "work" / "batches" / "batch_001.csv"

    def run_cli(self, *args, script="preannotate.py", env=None):
        e = dict(os.environ)
        e.update(env or {})
        return subprocess.run([sys.executable, str(self.ws / "scripts" / script), *args], capture_output=True, text=True, cwd=self.ws, env=e)

    def pre(self, name="batch_001"):
        return self.ws / "work" / "preannotated" / f"{name}_preannotated.csv"

    def rows(self, path):
        return FX.read(path)[1]


class TestPreservationAndNoAI(Base):
    def test_csv_preservation_and_schema(self):
        header, rows = FX.make_batch(self.batch, n=8)
        before = hashlib.md5(self.batch.read_bytes()).hexdigest()
        r = self.run_cli("run", "--batch", str(self.batch), "--limit", "3", "--no-frames")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(hashlib.md5(self.batch.read_bytes()).hexdigest(), before, "input batch must never be modified")
        h2, out = FX.read(self.pre())
        self.assertEqual(h2[:len(header)], header, "original columns must keep their order")
        self.assertEqual(h2[len(header):], P.AI_COLS)
        self.assertEqual(len(out), len(rows))
        for a, b in zip(rows, out):
            for c in header:
                self.assertEqual(a[c], b[c], f"original cell changed: {c}")
        self.assertEqual(self.pre().read_bytes()[:3], b"\xef\xbb\xbf", "UTF-8 BOM kept (Excel-friendly)")

    def test_unicode_and_zero_width_preserved(self):
        header, rows = FX.make_batch(self.batch, n=2)
        rows[0]["source_video_title"] = "Título ñ 日本語 \u200b"
        rows[0]["transcript_excerpt"] = "ab\u200bcd 😀"
        FX.write(self.batch, header, rows)
        r = self.run_cli("run", "--batch", str(self.batch), "--no-frames")
        self.assertEqual(r.returncode, 0, r.stderr)
        out = self.rows(self.pre())
        self.assertEqual(out[0]["source_video_title"], "Título ñ 日本語 \u200b")
        self.assertEqual(out[0]["transcript_excerpt"], "ab\u200bcd 😀")

    def test_provider_none_makes_no_judgments(self):
        FX.make_batch(self.batch, n=4)
        r = self.run_cli("run", "--batch", str(self.batch))
        self.assertEqual(r.returncode, 0, r.stderr)
        out = self.rows(self.pre())
        for row in out:
            self.assertEqual(row["ai_status"], "NO_AI_ANALYSIS")
            for c in P.ANNOT_COLS:
                self.assertEqual(row[c], "", f"provider none must not fill {c}")
        html = (self.ws / "work" / "review" / "batch_001_review_report.html").read_text(encoding="utf-8")
        self.assertIn("UNVERIFIED", html)
        self.assertIn("NO_AI_ANALYSIS", html)

    def test_default_provider_is_none(self):
        with open(WS_REAL / "config" / "ai_providers.json", encoding="utf-8") as fh:
            cfg = json.load(fh)
        self.assertEqual(cfg["default_provider"], "none")
        self.assertNotIn("api_key", json.dumps(cfg).lower().replace("api_key_env", ""))


class TestFrames(Base):
    def _check(self, backend):
        FX.make_batch(self.batch, n=2)
        r = self.run_cli("run", "--batch", str(self.batch), "--frame-backend", backend, "--frames", "4")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        from PIL import Image
        fdir = self.ws / "work" / "frames"
        files = sorted(fdir.rglob("*.jpg"))
        self.assertEqual(len(files), 8, r.stdout)
        for f in files:
            with Image.open(f) as im:
                self.assertLessEqual(im.size[0], 448)
            self.assertGreater(f.stat().st_size, 200)

    @unittest.skipUnless(HAVE_AV, "needs av + pillow")
    def test_frames_av(self):
        self._check("av")

    @unittest.skipUnless(HAVE_AV and HAVE_FFMPEG, "needs ffmpeg + test video")
    def test_frames_ffmpeg(self):
        self._check("ffmpeg")

    @unittest.skipUnless(HAVE_AV and HAVE_CV, "needs opencv + test video")
    def test_frames_opencv(self):
        self._check("opencv")

    def test_frame_times_inside_window(self):
        t = P.frame_times(100, 130, 4)
        self.assertEqual(len(t), 4)
        self.assertTrue(all(100 <= x <= 130 for x in t))
        self.assertEqual(P.frame_times(0, 10, 0), [])

    def test_forced_missing_backend_is_a_clear_error(self):
        """Independent of what is installed: hide PyAV/Pillow/OpenCV via sys.modules and ffmpeg via PATH."""
        from unittest import mock
        with mock.patch.dict(sys.modules, {"av": None, "PIL": None, "cv2": None}), mock.patch("shutil.which", return_value=None):
            self.assertIsNone(P.pick_backend("auto"), "auto -> None when nothing is installed (pipeline falls back to transcript-only)")
            for name in ("av", "ffmpeg", "opencv"):
                with self.assertRaises(P.FrameError):
                    P.pick_backend(name)
        with self.assertRaises(P.FrameError):
            P.pick_backend("nonsense")

    def test_cli_forced_backend_not_available_message(self):
        FX.make_batch(self.batch, n=1)
        empty = self.tmp / "empty_path_dir"
        empty.mkdir(exist_ok=True)
        r = self.run_cli("run", "--batch", str(self.batch), "--frame-backend", "ffmpeg", env={"PATH": str(empty)})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not available", r.stderr + r.stdout)

    def test_standalone_frame_script(self):
        if not self.have_video:
            self.skipTest("needs av + pillow")
        FX.make_batch(self.batch, n=3)
        r = self.run_cli("--batch", str(self.batch), "--limit", "2", script="extract_candidate_frames.py")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertEqual(len(list((self.ws / "work" / "frames").rglob("*.jpg"))), 8)


class TestMissingInputs(Base):
    def test_missing_video_and_transcript(self):
        header, rows = FX.make_batch(self.batch, n=3)
        rows[0]["source_video_id"] = "local_unknown_video"          # not in registry: no video, no transcript
        rows[0]["segment_id"] = "local_unknown_video_00005_00025"
        FX.write(self.batch, header, rows)
        stub = Stub(lambda b, p: (200, wrap(good(), p)))
        try:
            r = self.run_cli("run", "--batch", str(self.batch), "--provider", "openai_compat", "--model", "test-model", "--base-url", stub.openai)
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
            out = {x["segment_id"]: x for x in self.rows(self.pre())}
            self.assertEqual(out["local_unknown_video_00005_00025"]["ai_status"], "NO_EVIDENCE")
            for c in P.ANNOT_COLS:
                self.assertEqual(out["local_unknown_video_00005_00025"][c], "", "no evidence -> nothing filled")
            self.assertEqual(len(stub.requests), 2, "the AI must not be called for the row with no evidence")
        finally:
            stub.close()

    def test_corrupt_transcript_does_not_crash(self):
        FX.make_batch(self.batch, n=2)
        (self.ws / "work" / "transcripts" / "local_fixture1.json").write_text("{not valid json", encoding="utf-8")
        r = self.run_cli("run", "--batch", str(self.batch), "--no-frames")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertEqual(self.rows(self.pre())[0]["ai_status"], "NO_AI_ANALYSIS")

    def test_video_missing_transcript_present_marks_timing_flag(self):
        FX.make_batch(self.batch, n=2)
        reg = FX.read(self.ws / "work" / "video_registry.csv")
        reg[1][0]["video_file"] = str(self.tmp / "does_not_exist.mp4")
        FX.write(self.ws / "work" / "video_registry.csv", reg[0], reg[1])
        r = self.run_cli("run", "--batch", str(self.batch))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertIn("video_file_not_found", (self.ws / "work" / "preannotated" / "batch_001_ai_details.jsonl").read_text(encoding="utf-8"))

    def test_not_an_annotation_sheet(self):
        bad = self.ws / "work" / "batches" / "bad.csv"
        bad.write_text("a,b\n1,2\n", encoding="utf-8")
        r = self.run_cli("run", "--batch", str(bad))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("annotation sheet", r.stderr)


class TestHumanDataProtection(Base):
    def test_completed_rows_not_overwritten(self):
        header, rows = FX.make_batch(self.batch, n=5)
        rows[0].update(clip_quality_label="Weak", annotator_id="human_a", evidence_type_used="human_review", label_confidence="0.7", hook_strength="2", payoff_strength="1",
                       standalone_context="2", clip_completeness="3")
        rows[1]["hook_type"] = "crash"                                   # partially filled by a human => treated as touched
        rows[2]["notes"] = "my note"                                     # notes alone do not block, but are never changed
        FX.write(self.batch, header, rows)
        stub = Stub(lambda b, p: (200, wrap(good(), p)))
        try:
            r = self.run_cli("run", "--batch", str(self.batch), "--no-frames", "--provider", "openai_compat", "--model", "m", "--base-url", stub.openai)
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        finally:
            stub.close()
        out = self.rows(self.pre())
        for i in (0, 1):
            self.assertEqual(out[i]["ai_status"], "SKIPPED_ALREADY_ANNOTATED")
            for c in header:
                self.assertEqual(out[i][c], rows[i][c], f"human row changed: {c}")
        self.assertEqual(out[2]["notes"], "my note")
        self.assertEqual(len(stub.requests), 3, "AI called only for the 3 untouched rows")

    def test_ai_never_fills_human_owned_columns(self):
        FX.make_batch(self.batch, n=3)
        stub = Stub(lambda b, p: (200, wrap(good(), p)))
        try:
            r = self.run_cli("run", "--batch", str(self.batch), "--provider", "openai_compat", "--model", "m", "--base-url", stub.openai)
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        finally:
            stub.close()
        for row in self.rows(self.pre()):
            for c in ("annotator_id", "annotation_date", "evidence_type_used", "label_confidence", "adjust_start_seconds", "adjust_end_seconds", "time_to_hook_seconds",
                      "audio_interest", "has_dead_time", "notes", "human_review_status"):
                self.assertEqual(row[c], "", f"{c} must stay blank")

    def test_hand_edited_output_is_not_overwritten(self):
        FX.make_batch(self.batch, n=3)
        self.run_cli("run", "--batch", str(self.batch), "--no-frames", "--limit", "1")
        out = self.pre()
        txt = out.read_text(encoding="utf-8-sig").replace("NO_AI_ANALYSIS", "NO_AI_ANALYSIS EDITED_BY_HAND", 1)
        out.write_text(txt, encoding="utf-8-sig")
        edited = out.read_bytes()
        r = self.run_cli("run", "--batch", str(self.batch), "--no-frames", "--limit", "1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(out.read_bytes(), edited, "hand-edited file must not be overwritten")
        self.assertTrue(list(out.parent.glob("batch_001_preannotated.*.csv")), "a new timestamped file must be written instead")


class TestAIGuardrails(Base):
    def _run(self, responder, *extra, n=2, provider="openai_compat", frames=True):
        FX.make_batch(self.batch, n=n)
        stub = Stub(responder)
        try:
            base = ["--base-url", stub.openai] if provider == "openai_compat" else ["--base-url", stub.ollama]
            args = ["run", "--batch", str(self.batch), "--provider", provider, "--model", "test-model", *base, *extra] + ([] if frames else ["--no-frames"])
            r = self.run_cli(*args)
            return r, stub
        finally:
            stub.close()

    def test_prefill_basis_cap_and_policy(self):
        if not self.have_video:
            self.skipTest("needs av + pillow for frames")
        r, stub = self._run(lambda b, p: (200, wrap(good("Excellent", 0.9), p)))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        row = self.rows(self.pre())[0]
        self.assertEqual(row["ai_status"], "AI_UNVERIFIED")
        self.assertEqual(row["clip_quality_label"], "Strong", "AI never suggests Excellent (cap)")
        self.assertEqual(row["ai_suggested_label"], "Strong")
        for c, v in (("hook_strength", "7"), ("payoff_strength", "6"), ("standalone_context", "7"), ("clip_completeness", "6"), ("hook_type", "crash")):
            self.assertEqual(row[c], v)
        self.assertEqual(row["event_category"], "car_crashes", "invalid category filtered out")
        self.assertEqual(row["replay_potential"], "", "speculative field not prefilled by default")
        self.assertEqual(row["main_event"], "", "text fields not prefilled by default")
        self.assertEqual(row["audio_interest"], "")
        self.assertIn("policy_never_fill", row["ai_fields_withheld"])
        self.assertIn("unknown_field", row["ai_fields_withheld"])
        self.assertEqual(row["ai_evidence_basis"], "transcript+visual")
        req = stub.requests[0]["json"]
        content = req["messages"][0]["content"]
        self.assertEqual(sum(1 for c in content if c["type"] == "image_url"), 4, "4 frames sent")
        self.assertIsNone(stub.requests[0]["auth"], "no key configured -> no auth header")

    def test_label_cap_follows_policy_file(self):
        if not self.have_video:
            self.skipTest("needs av + pillow for frames")
        pol = self.ws / "config" / "preannotate_policy.json"
        with open(pol, encoding="utf-8") as fh:
            d = json.load(fh)
        d["max_ai_label"] = "Moderate"
        pol.write_text(json.dumps(d), encoding="utf-8")
        r, _ = self._run(lambda b, p: (200, wrap(good("Strong", 0.9), p)))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertEqual(self.rows(self.pre())[0]["clip_quality_label"], "Moderate")

    def test_uncertain_predictions_left_blank(self):
        low = json.dumps({"fields": {"hook_strength": {"value": 8, "basis": "both", "confidence": 0.3, "evidence": "x"},
                                     "payoff_strength": {"value": 8, "basis": "both", "confidence": 0.49, "evidence": "x"},
                                     "surprise": {"value": 4, "basis": "visual", "confidence": 0.9, "evidence": "x"}},
                          "label": {"value": "Strong", "basis": "both", "confidence": 0.9, "reason": "x"}})
        r, _ = self._run(lambda b, p: (200, wrap(low, p)))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        row = self.rows(self.pre())[0]
        self.assertEqual(row["hook_strength"], "")
        self.assertEqual(row["payoff_strength"], "")
        self.assertEqual(row["clip_quality_label"], "", "label requires the four required ratings to be supported")
        self.assertIn("below_min_confidence", row["ai_fields_withheld"])
        self.assertIn("required_ratings_not_supported", row["ai_rationale"])
        if self.have_video:
            self.assertEqual(row["surprise"], "4")

    def test_label_confidence_threshold(self):
        if not self.have_video:
            self.skipTest("needs av + pillow for frames")
        r, _ = self._run(lambda b, p: (200, wrap(good("Strong", 0.4), p)))
        row = self.rows(self.pre())[0]
        self.assertEqual(row["clip_quality_label"], "")
        self.assertEqual(row["hook_strength"], "7", "supported ratings are still pre-filled")
        self.assertIn("label_confidence_below_threshold", row["ai_rationale"])

    def test_transcript_only_never_gives_label_and_claims_are_checked(self):
        resp = json.dumps({"fields": {"humor": {"value": 6, "basis": "transcript", "confidence": 0.95, "evidence": "x"},
                                      "chaos": {"value": 9, "basis": "transcript", "confidence": 0.95, "evidence": "x"},
                                      "action": {"value": 9, "basis": "visual", "confidence": 0.95, "evidence": "claims frames that were not sent"},
                                      "hook_strength": {"value": 9, "basis": "both", "confidence": 0.95, "evidence": "x"},
                                      "payoff_strength": {"value": 9, "basis": "both", "confidence": 0.95, "evidence": "x"}, "standalone_context": {"value": 9, "basis": "both", "confidence": 0.95, "evidence": "x"},
                                      "clip_completeness": {"value": 9, "basis": "both", "confidence": 0.95, "evidence": "x"}},
                           "label": {"value": "Strong", "basis": "transcript", "confidence": 0.95, "reason": "cue words"}})
        r, _ = self._run(lambda b, p: (200, wrap(resp, p)), frames=False)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        row = self.rows(self.pre())[0]
        self.assertEqual(row["clip_quality_label"], "", "transcript-only evidence must never produce a quality label")
        self.assertEqual(row["humor"], "6", "transcript-only allowed field accepted (confidence capped at 0.5)")
        self.assertEqual(row["chaos"], "", "transcript-only evidence not allowed for chaos")
        self.assertEqual(row["action"], "", "visual claim without frames rejected")
        self.assertEqual(row["hook_strength"], "")
        self.assertIn("too_few_frames", row["ai_rationale"])
        self.assertIn("0.50", row["ai_overall_confidence"] or "0.50")

    def test_malformed_and_failing_providers(self):
        cases = {"not json at all": (200, lambda p: wrap("I cannot do that", p)), "http 500": (500, lambda p: {"error": "boom"}),
                 "wrong shape": (200, lambda p: {"unexpected": True})}
        for name, (code, mk) in cases.items():
            with self.subTest(name):
                shutil.rmtree(self.ws / "work" / "preannotated", ignore_errors=True)
                r, _ = self._run(lambda b, p, code=code, mk=mk: (code, mk(p)), n=1, frames=False)
                self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
                row = self.rows(self.pre())[0]
                self.assertTrue(row["ai_status"].startswith("ERROR"), row["ai_status"])
                for c in P.ANNOT_COLS:
                    self.assertEqual(row[c], "", f"error must not fill {c}")

    def test_out_of_range_and_bad_values_withheld(self):
        bad = json.dumps({"fields": {"hook_strength": {"value": 11, "basis": "both", "confidence": 0.9, "evidence": "x"},
                                     "surprise": {"value": "high", "basis": "both", "confidence": 0.9, "evidence": "x"},
                                     "humor": {"value": 5, "basis": "telepathy", "confidence": 0.9, "evidence": "x"},
                                     "hook_type": {"value": "teleport", "basis": "both", "confidence": 0.9, "evidence": "x"},
                                     "suspense": {"value": 5, "basis": "both", "confidence": 7, "evidence": "x"},
                                     "requires_context": {"value": "yes", "basis": "both", "confidence": 0.9, "evidence": "x"}},
                          "label": {"value": "Amazing", "basis": "both", "confidence": 0.9, "reason": "x"}})
        r, _ = self._run(lambda b, p: (200, wrap(bad, p)), n=1)
        row = self.rows(self.pre())[0]
        for c in ("hook_strength", "surprise", "humor", "hook_type", "suspense", "requires_context", "clip_quality_label"):
            self.assertEqual(row[c], "", c)

    def test_connection_refused_is_reported_not_faked(self):
        FX.make_batch(self.batch, n=1)
        r = self.run_cli("run", "--batch", str(self.batch), "--no-frames", "--provider", "ollama", "--model", "m", "--base-url", "http://127.0.0.1:9")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        row = self.rows(self.pre())[0]
        self.assertIn("provider_unavailable", row["ai_status"])
        self.assertEqual(row["hook_strength"], "")

    def test_ollama_request_shape(self):
        if not self.have_video:
            self.skipTest("needs av + pillow for frames")
        r, stub = self._run(lambda b, p: (200, wrap(good("Moderate", 0.8), p)), provider="ollama", n=1)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        req = stub.requests[0]
        self.assertTrue(req["path"].endswith("/api/chat"))
        j = req["json"]
        self.assertEqual(j["model"], "test-model")
        self.assertFalse(j["stream"])
        self.assertEqual(j["options"]["temperature"], 0)
        self.assertEqual(len(j["messages"][0]["images"]), 4)
        self.assertIn("UNVERIFIED", j["messages"][0]["content"])
        self.assertIn("Do not output Excellent", j["messages"][0]["content"])
        self.assertEqual(self.rows(self.pre())[0]["clip_quality_label"], "Moderate")

    def test_api_key_from_env_only(self):
        FX.make_batch(self.batch, n=1)
        stub = Stub(lambda b, p: (200, wrap(good(), p)))
        try:
            r = self.run_cli("run", "--batch", str(self.batch), "--no-frames", "--provider", "openai_compat", "--model", "m", "--base-url", stub.openai,
                             "--api-key-env", "MY_TEST_KEY_VAR", env={"MY_TEST_KEY_VAR": "secret-value-123"})
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
            self.assertEqual(stub.requests[0]["auth"], "Bearer secret-value-123")
            blob = "".join(p.read_text(encoding="utf-8", errors="ignore") for p in (self.ws / "work").rglob("*") if p.is_file() and p.suffix in (".csv", ".jsonl", ".json", ".html"))
            self.assertNotIn("secret-value-123", blob, "key must never be written to any output")
            r2 = self.run_cli("run", "--batch", str(self.batch), "--provider", "openai_compat", "--model", "m", "--api-key-env", "UNSET_VAR_XYZ", "--redo")
            self.assertNotEqual(r2.returncode, 0)
        finally:
            stub.close()

    def test_unit_normalize_rules(self):
        pol = P.load_policy()
        parsed = P.parse_json_text("```json\n" + good("Strong", 0.9) + "\n```")
        n = P.normalize(parsed, {"frames_count": 4, "has_transcript": True}, pol)
        self.assertEqual(n["label"]["final"], "Strong")
        n2 = P.normalize(parsed, {"frames_count": 2, "has_transcript": True}, pol)
        self.assertEqual(n2["label"]["final"], "")
        n3 = P.normalize(parsed, {"frames_count": 4, "has_transcript": False}, pol)
        self.assertEqual(n3["label"]["final"], "")
        with self.assertRaises(ValueError):
            P.parse_json_text("no braces here")


class TestValidatorAndFinalize(Base):
    def _prefilled(self, n=3, label="Strong"):
        if not self.have_video:
            self.skipTest("needs av + pillow for frames")
        FX.make_batch(self.batch, n=n)
        stub = Stub(lambda b, p: (200, wrap(good(label, 0.9), p)))
        try:
            r = self.run_cli("run", "--batch", str(self.batch), "--provider", "openai_compat", "--model", "m", "--base-url", stub.openai)
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        finally:
            stub.close()

    def _validate(self, sheet, out):
        return subprocess.run([sys.executable, str(self.ws / "scripts" / "validate_annotations.py"), "--sheets", str(sheet), "--out-dir", str(out)], capture_output=True, text=True, cwd=self.ws)

    def test_unreviewed_ai_rows_cannot_pass_the_existing_validator(self):
        self._prefilled()
        out = self.ws / "work" / "vout"
        r = self._validate(self.pre(), out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(FX.read(out / "segment_intelligence_labeled.csv")[1]), 0, "AI-prefilled rows must not become labeled data")
        errs = FX.read(out / "annotation_errors.csv")[1]
        self.assertTrue(errs and all("annotator_id missing" in e["errors"] for e in errs))

    def test_schema_check_command_confirms_values_valid(self):
        self._prefilled()
        r = self.run_cli("check", "--sheet", str(self.pre()))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        res = json.loads(r.stdout)
        self.assertEqual(res["touched_rows"], 3)
        self.assertEqual(res["valid_after_simulated_human_fields"], 3, res)

    def test_full_review_flow_with_finalize_and_validator(self):
        self._prefilled(n=4)
        reviewed = self.ws / "work" / "annotations" / "batch_001_review.csv"
        h, rows = FX.read(self.pre())
        for i, row in enumerate(rows):
            row["annotator_id"], row["evidence_type_used"], row["label_confidence"] = "reviewer_one", "human_review", "0.8"
            row["human_review_status"] = ["verified", "edited", "rejected_ai", ""][i]
        rows[1]["hook_strength"] = "3"                                   # human edit
        FX.write(reviewed, h, rows)
        r = self.run_cli("--reviewed", str(reviewed), "--validate", script="finalize_reviewed.py")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        final = self.ws / "work" / "annotations" / "batch_001_final.csv"
        fh, frows = FX.read(final)
        self.assertEqual(fh, P.FIELDS + ["ai_assist_status"])
        self.assertEqual(len(frows), 3, "the unreviewed AI-prefilled row (no status) must not be exported")
        st = {x["segment_id"]: x["ai_assist_status"] for x in frows}
        self.assertEqual(sorted(st.values()), ["edited", "rejected_ai", "verified"])
        rej = next(x for x in frows if x["ai_assist_status"] == "rejected_ai")
        self.assertEqual(rej["hook_strength"], "", "rejected AI values cleared")
        self.assertEqual(rej["clip_quality_label"], "")
        prov = FX.read(final.with_name("batch_001_final_provenance.csv"))[1]
        self.assertEqual(len(prov), 3)
        v = self._validate(final, self.ws / "work" / "vout2")
        self.assertEqual(v.returncode, 0, v.stderr)
        labeled = FX.read(self.ws / "work" / "vout2" / "segment_intelligence_labeled.csv")[1]
        self.assertEqual(len(labeled), 2, "verified + edited rows pass; the cleared rejected row is untouched and ignored")
        self.assertTrue(all(x["annotator_id"] == "reviewer_one" for x in labeled))

    def test_finalize_rules(self):
        self._prefilled(n=4)
        h, rows = FX.read(self.pre())
        rows[0].update(annotator_id="AI", evidence_type_used="human_review", label_confidence="0.7", human_review_status="verified")
        rows[1].update(annotator_id="reviewer_one", evidence_type_used="", label_confidence="0.7", human_review_status="verified")
        rows[2].update(annotator_id="reviewer_one", evidence_type_used="human_review", label_confidence="0.7", human_review_status="verified", hook_strength="2")
        rows[3].update(annotator_id="reviewer_one", evidence_type_used="human_review", label_confidence="0.7", human_review_status="maybe")
        reviewed = self.ws / "work" / "annotations" / "x_review.csv"
        FX.write(reviewed, h, rows)
        r = self.run_cli("--reviewed", str(reviewed), script="finalize_reviewed.py")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        out = r.stdout
        self.assertIn("must be YOU", out)
        self.assertIn("evidence_type_used is empty", out)
        self.assertIn("recorded as edited", out)
        self.assertIn("not recognised", out)
        frows = FX.read(self.ws / "work" / "annotations" / "x_final.csv")[1]
        self.assertEqual([x["ai_assist_status"] for x in frows], ["edited"])

    def test_automation_bias_warning(self):
        self._prefilled(n=12)
        h, rows = FX.read(self.pre())
        for row in rows:
            row.update(annotator_id="reviewer_one", evidence_type_used="human_review", label_confidence="0.7", human_review_status="verified")
        reviewed = self.ws / "work" / "annotations" / "all_review.csv"
        FX.write(reviewed, h, rows)
        r = self.run_cli("--reviewed", str(reviewed), script="finalize_reviewed.py")
        self.assertIn("WARNING", r.stdout)
        self.assertIn("identical to the AI", r.stdout)

    def test_manual_rows_pass_through_finalize(self):
        FX.make_batch(self.batch, n=2)
        self.run_cli("run", "--batch", str(self.batch), "--no-frames")           # provider none
        h, rows = FX.read(self.pre())
        rows[0].update(annotator_id="reviewer_one", evidence_type_used="human_review", clip_quality_label="Weak", label_confidence="0.6",
                       hook_strength="2", payoff_strength="2", standalone_context="3", clip_completeness="3")
        reviewed = self.ws / "work" / "annotations" / "m_review.csv"
        FX.write(reviewed, h, rows)
        r = self.run_cli("--reviewed", str(reviewed), script="finalize_reviewed.py")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        frows = FX.read(self.ws / "work" / "annotations" / "m_final.csv")[1]
        self.assertEqual(len(frows), 2)
        self.assertEqual(frows[0]["ai_assist_status"], "manual")


class TestBatchingMemoryResume(Base):
    def test_low_memory_batches_and_resume(self):
        FX.make_batch(self.batch, n=24)
        peaks = []
        for k in range(4):
            r = self.run_cli("run", "--batch", str(self.batch), "--limit", "6")
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
            self.assertIn("to process now: 6", r.stdout.replace("batch: 24 row(s) | ", "")) if k == 0 else None
            lines = (self.ws / "work" / "preannotated" / "batch_001_ai_details.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 6 * (k + 1), "each run processes exactly its batch of 6 new candidates")
            if resource:
                peaks.append(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024)
        r = self.run_cli("run", "--batch", str(self.batch), "--limit", "6")
        self.assertIn("to process now: 0", r.stdout)
        out = self.rows(self.pre())
        self.assertEqual(sum(1 for x in out if x["ai_status"]), 24)
        if resource:
            self.assertLess(max(peaks), 400, f"peak child memory MB per run: {peaks}")
            print(f"\n[low-memory test] max child RSS over 4 batches: {max(peaks):.0f} MB (24 candidates, {'frames' if self.have_video else 'no frames'})")

    def test_resume_after_provider_error_reprocesses_only_failed_rows(self):
        FX.make_batch(self.batch, n=4)
        state = {"fail": True}
        stub = Stub(lambda b, p: (500, {"e": 1}) if state["fail"] else (200, wrap(good("Moderate", 0.8), p)))
        try:
            args = ["run", "--batch", str(self.batch), "--no-frames", "--provider", "openai_compat", "--model", "m", "--base-url", stub.openai]
            self.run_cli(*args)
            self.assertTrue(all(x["ai_status"].startswith("ERROR") for x in self.rows(self.pre())))
            state["fail"] = False
            r = self.run_cli(*args)
            self.assertIn("to process now: 4", r.stdout)
        finally:
            stub.close()
        self.assertTrue(all(x["ai_status"] == "AI_UNVERIFIED" for x in self.rows(self.pre())))


class TestPackAndImport(Base):
    def test_pack_then_import(self):
        if not self.have_video:
            self.skipTest("needs av + pillow for frames")
        header, rows = FX.make_batch(self.batch, n=3)
        r = self.run_cli("run", "--batch", str(self.batch), "--provider", "pack", "--limit", "2")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        packs = sorted((self.ws / "work" / "ai_packs" / "batch_001").glob("*"))
        self.assertEqual(len(packs), 2)
        self.assertTrue((packs[0] / "prompt.txt").exists())
        self.assertEqual(len(list(packs[0].glob("*.jpg"))), 4)
        out = self.rows(self.pre())
        self.assertEqual(out[0]["ai_status"], "PACK_EXPORTED")
        self.assertEqual(out[0]["hook_strength"], "")
        resp = self.ws / "answers.jsonl"
        sid0, sid1, sid2 = rows[0]["segment_id"], rows[1]["segment_id"], rows[2]["segment_id"]
        resp.write_text("\n".join([json.dumps({"segment_id": sid0, "response": good("Strong", 0.9), "model": "someassistant"}),
                                   json.dumps({"segment_id": sid1, "response": "garbage"}),
                                   json.dumps({"segment_id": sid2, "response": good("Strong", 0.9)}),     # no evidence record (not packed)
                                   json.dumps({"segment_id": "nope", "response": good()})]), encoding="utf-8")
        r = self.run_cli("import-suggestions", "--batch", str(self.batch), "--responses", str(resp))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertIn("imported 1 response(s); 3 problem(s)", r.stdout)
        out = self.rows(self.pre())
        self.assertEqual(out[0]["ai_status"], "AI_UNVERIFIED")
        self.assertEqual(out[0]["ai_provider"], "manual_import")
        self.assertEqual(out[0]["clip_quality_label"], "Strong")
        self.assertTrue(out[1]["ai_status"].startswith("ERROR"))
        self.assertEqual(out[2]["ai_status"], "")


class TestReport(Base):
    def test_report_content_and_escaping(self):
        FX.make_srt(self.srt, seconds=88, inject='AT&T said "hi" a<b')
        header, rows = FX.make_batch(self.batch, n=3)
        rows[0]["source_video_title"] = "<img src=x onerror=alert(1)>"
        FX.write(self.batch, header, rows)
        r = self.run_cli("run", "--batch", str(self.batch), "--transcript", str(self.srt))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        html = (self.ws / "work" / "review" / "batch_001_review_report.html").read_text(encoding="utf-8")
        self.assertIn("local_fixture1_00000_00020", html)
        self.assertIn("AT&amp;T said &quot;hi&quot; a&lt;b", html, "transcript text must be HTML-escaped")
        self.assertIn("&lt;img src=x onerror=alert(1)&gt;", html, "CSV-provided text must be HTML-escaped")
        self.assertNotIn("<img src=x", html)
        self.assertNotIn("<script", html.lower())
        self.assertIn("UNVERIFIED", html)
        self.assertIn("Needs human verification", html)
        if self.have_video:
            self.assertIn("../frames/", html)
        q = FX.read(self.ws / "work" / "review" / "batch_001_review_queue.csv")[1]
        self.assertEqual(len(q), 3)

    def test_timing_flags_surface_first(self):
        header, rows = FX.make_batch(self.batch, n=3)
        rows[2]["end_seconds"] = "500"                                   # beyond the 90 s video
        rows[2]["segment_duration_seconds"] = "490"
        FX.write(self.batch, header, rows)
        r = self.run_cli("run", "--batch", str(self.batch), "--no-frames")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        q = FX.read(self.ws / "work" / "review" / "batch_001_review_queue.csv")[1]
        self.assertEqual(q[0]["review_priority"], "1")
        self.assertIn("window_beyond_video_duration", q[0]["timing_flags"])

    def test_srt_override_and_context(self):
        FX.make_batch(self.batch, n=1)
        reg = FX.read(self.ws / "work" / "video_registry.csv")
        reg[1][0]["transcript_file"] = ""
        FX.write(self.ws / "work" / "video_registry.csv", reg[0], reg[1])
        (self.ws / "work" / "transcripts" / "local_fixture1.json").unlink(missing_ok=True)
        r = self.run_cli("run", "--batch", str(self.batch), "--no-frames", "--transcript", str(self.srt), "--key", "local_fixture1")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        d = json.loads((self.ws / "work" / "preannotated" / "batch_001_ai_details.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertTrue(d["evidence"]["has_transcript"])
        self.assertEqual(d["evidence"]["transcript_source"], "override_file")
        zones = {x["zone"] for x in d["context"]["lines"]}
        self.assertIn("in", zones)


class TestConfigAndCompat(Base):
    def test_invalid_policy_is_an_error_not_a_silent_fallback(self):
        FX.make_batch(self.batch, n=1)
        (self.ws / "config" / "preannotate_policy.json").write_text("{broken", encoding="utf-8")
        r = self.run_cli("run", "--batch", str(self.batch), "--no-frames")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("policy", (r.stderr + r.stdout).lower())

    def test_python311_syntax(self):
        files = list((WS_REAL / "scripts").glob("*.py")) + list(HERE.glob("*.py"))
        for f in files:
            with self.subTest(f.name):
                ast.parse(f.read_text(encoding="utf-8"), feature_version=(3, 11))

    def test_existing_scripts_unchanged(self):
        base = {}
        for line in (HERE / "existing_scripts_md5.txt").read_text(encoding="utf-8").splitlines():
            if line.strip():
                h, name = line.split()
                base[name] = h
        for name, h in base.items():
            self.assertEqual(hashlib.md5((WS_REAL / "scripts" / name).read_bytes()).hexdigest(), h, f"existing script changed: {name}")

    def test_validator_constants_are_reused(self):
        self.assertIs(P.V, V)
        self.assertEqual(P.FIELDS[:3], ["segment_id", "source_video_id", "source_video_title"])
        self.assertEqual(len(P.FIELDS), 61)

    def test_existing_workflow_still_runs(self):
        """register -> import -> build_queue -> validate (the pre-existing pipeline) on the fixture, without touching pre-annotation."""
        ws = self.ws
        for p in (ws / "work").glob("*"):
            shutil.rmtree(p) if p.is_dir() else p.unlink()
        (ws / "inputs" / "videos").mkdir(parents=True, exist_ok=True)
        (ws / "inputs" / "transcripts").mkdir(parents=True, exist_ok=True)
        shutil.copy(self.srt, ws / "inputs" / "transcripts" / "fixture_video.srt")
        for name, args in (("register_videos.py", []), ("import_transcripts.py", []), ("build_queue.py", ["--per-video", "4", "--no-chapters", "--blind-controls"]), ("progress_report.py", [])):
            r = self.run_cli(*args, script=name)
            self.assertEqual(r.returncode, 0, f"{name}: {r.stderr}{r.stdout}")
        q = FX.read(ws / "work" / "annotation_sheet_master.csv")[1]
        self.assertGreater(len(q), 0)
        h, rows = FX.read(ws / "work" / "annotation_sheet_master.csv")
        row = rows[0]
        row.update(annotator_id="reviewer_one", evidence_type_used="human_review", clip_quality_label="Moderate", label_confidence="0.6", hook_strength="5",
                   payoff_strength="5", standalone_context="5", clip_completeness="5")
        FX.write(ws / "work" / "annotations" / "m.csv", h, rows)
        v = self.run_cli("--sheets", str(ws / "work" / "annotations" / "m.csv"), script="validate_annotations.py")
        self.assertEqual(v.returncode, 0, v.stderr + v.stdout)
        self.assertEqual(len(FX.read(ws / "work" / "labeled_output" / "segment_intelligence_labeled.csv")[1]), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
