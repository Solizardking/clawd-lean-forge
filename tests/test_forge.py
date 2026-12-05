"""Fast unit tests: no network, no Lean/cargo builds."""
import io
import json
import os
import tarfile
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from clawd_forge import aristotle, clef, generate, llm, verdicts


class FakeTransport:
    def __init__(self):
        self.bodies = []

    def __call__(self, body):
        self.bodies.append(json.loads(json.dumps(body)))
        n = len(self.bodies)
        return {"choices": [{"message": {"content": f"answer {n}",
                                          "reasoning_details": [{"type": "reasoning.text", "text": f"why {n}"}]}}],
                "usage": {"total_tokens": 10}}


class TestLLM(unittest.TestCase):
    def test_reasoning_enabled_and_model_default(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            c = llm.OpenRouter(transport=FakeTransport())
            b = c.body([{"role": "user", "content": "x"}])
            self.assertEqual(b["model"], "qwen/qwen4-35b-a3b")
            self.assertTrue(b["reasoning"]["enabled"])

    def test_reasoning_details_preserved_across_turns(self):
        t = FakeTransport()
        conv = llm.OpenRouter(transport=t).conversation("sys")
        self.assertEqual(conv.ask("one"), "answer 1")
        conv.ask("two")
        second = t.bodies[1]["messages"]
        asst = [m for m in second if m["role"] == "assistant"]
        self.assertEqual(asst[0]["reasoning_details"], [{"type": "reasoning.text", "text": "why 1"}])
        self.assertEqual([m["role"] for m in second], ["system", "user", "assistant", "user"])

    def test_no_key_means_mock(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(llm.key_present())
            self.assertIsNone(llm.get_llm())

    def test_no_key_never_calls_network(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                llm.OpenRouter().complete([{"role": "user", "content": "x"}])

    def test_extractors(self):
        self.assertEqual(llm.extract_block("hi\n```lean\ntheorem t : True := trivial\n```"), "theorem t : True := trivial")
        self.assertEqual(llm.extract_json('noise {"a": 1} tail'), {"a": 1})


class TestGenerate(unittest.TestCase):
    def test_strip_proofs_keeps_statements(self):
        src = "theorem a : 1 = 1 := by\n  rfl\n\ntheorem b : True := by\n  trivial\n"
        out = generate.strip_proofs(src)
        self.assertIn("theorem a : 1 = 1", out)
        self.assertIn("theorem b : True", out)
        self.assertNotIn("rfl", out)
        self.assertEqual(out.count("sorry"), 2)

    def test_vector_rendering_consistent(self):
        vs = [[0, 5, 0, 1, 0, 0, 5]]
        self.assertIn("5", generate.render_vectors_lean(vs))
        self.assertIn("5", generate.render_vectors_rust(vs))
        self.assertTrue(generate.render_vectors_lsc(vs).startswith("chk 0 5 0 1 0 0 5"))

    def test_mock_rust_generation(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {}, clear=True):
            out = Path(d) / "demo"
            m = generate.generate("vault", out, "rust", "vault", use_llm=True)
            self.assertEqual(m["generator"], "mock")
            spec = (out / "spec" / "Spec.lean").read_text()
            self.assertIn("sorry", spec)
            self.assertNotIn("{{", spec)
            self.assertNotIn("{{", (out / "program" / "src" / "logic.rs").read_text())
            self.assertTrue((out / "forge.json").exists())

    def test_with_proofs_has_no_sorry(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {}, clear=True):
            out = Path(d) / "demo"
            generate.generate("vault", out, "rust", "vault", with_proofs=True, use_llm=False)
            lines = [ln.strip() for ln in (out / "spec" / "Spec.lean").read_text().splitlines()]
            self.assertNotIn("sorry", lines)


class TestRobustness(unittest.TestCase):
    def test_strip_proofs_handles_term_proofs_and_lemmas(self):
        src = "lemma h (x : Nat) : x = x :=\n  rfl\n\ntheorem t : 1 = 1 := by\n  simp\n  omega\n"
        out = generate.strip_proofs(src)
        self.assertEqual(out.count(":= by\n  sorry"), 2)
        self.assertNotIn("rfl", out)
        self.assertNotIn("omega", out)

    def test_ask_json_retries_in_same_conversation_keeping_reasoning(self):
        replies = iter(["", "here: {\"a\": 1}"])
        bodies = []

        def tr(body):
            bodies.append(json.loads(json.dumps(body)))
            return {"choices": [{"message": {"content": next(replies), "reasoning_details": [{"t": len(bodies)}]}}],
                    "usage": {"prompt_tokens": 3, "completion_tokens": 4, "cost": 0.5,
                              "completion_tokens_details": {"reasoning_tokens": 2}}}
        before = llm.usage_snapshot()
        conv = llm.OpenRouter(transport=tr).conversation("sys")
        self.assertEqual(llm.ask_json(conv, "go"), {"a": 1})
        self.assertEqual(len(bodies), 2)
        asst = [m for m in bodies[1]["messages"] if m["role"] == "assistant"]
        self.assertEqual(asst[0]["reasoning_details"], [{"t": 1}])
        after = llm.usage_snapshot()
        self.assertEqual(after["calls"] - before["calls"], 2)
        self.assertAlmostEqual(after["cost_usd"] - before["cost_usd"], 1.0)
        self.assertEqual(after["reasoning_tokens"] - before["reasoning_tokens"], 4)

    def test_default_max_tokens_leaves_room_after_reasoning(self):
        self.assertGreaterEqual(llm.OpenRouter().max_tokens, 32768)


class TestVerdicts(unittest.TestCase):
    def test_lean_verdict(self):
        self.assertEqual(verdicts.lean_verdict({"build_ok": False}), "FAILED")
        self.assertEqual(verdicts.lean_verdict({"build_ok": True, "verified": True}), "PROVED")
        self.assertEqual(verdicts.lean_verdict({"build_ok": True, "source_holes": 1}), "SORRY")

    def test_overall_never_rounds_up(self):
        self.assertEqual(verdicts.overall({"a": {"verdict": "PROVED"}, "b": {"verdict": "SORRY"}}), "SORRY")
        self.assertEqual(verdicts.overall({"a": {"verdict": "PROVED"}, "b": {"verdict": "FAILED"}}), "FAILED")
        self.assertEqual(verdicts.overall({"a": {"verdict": "PASSED"}, "b": {"verdict": "SKIPPED"}}), "PASSED")


class TestAristotle(unittest.TestCase):
    def _src(self, d):
        s = Path(d) / "src"
        s.mkdir()
        (s / "Spec.lean").write_text("theorem t : True := trivial\n")
        return s

    def test_bundle_manifest_and_prompt(self):
        with tempfile.TemporaryDirectory() as d:
            plan = aristotle.bundle([self._src(d)], Path(d) / "out", "prove R1", 250, "x")
            self.assertEqual(plan["proposed_cap_credits"], 250)
            self.assertIn("NOT SUBMITTED", plan["status"])
            names = tarfile.open(Path(d) / "out" / "x.tar.gz").getnames()
            self.assertIn("PROMPT.txt", names)
            self.assertIn("src/Spec.lean", names)

    def test_refuses_secret_files(self):
        with tempfile.TemporaryDirectory() as d:
            s = self._src(d)
            (s / "deploy-keypair.json").write_text("[1,2,3]")
            with self.assertRaises(SystemExit):
                aristotle.bundle([s], Path(d) / "out", "p", 100)

    def test_cap_bounds(self):
        with tempfile.TemporaryDirectory() as d:
            s = self._src(d)
            for bad in (0, 5001):
                with self.assertRaises(SystemExit):
                    aristotle.bundle([s], Path(d) / "out", "p", bad)

    def test_prepare_without_backend_is_skipped(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(aristotle.prepare(Path("x.tar.gz"), "n")["status"], "SKIPPED")

    def test_prepare_never_submits_and_drops_token(self):
        calls = []

        def fake_post(url, body=None, files=None):
            calls.append(url)
            if url.endswith("/upload"):
                return {"bundle_id": "b1"}
            if url.endswith("/prover-first"):
                return {"closed": [], "remaining": [{"file": "A.lean", "lemma": "t"}], "files": []}
            if url.endswith("/submit/prepare"):
                return {"confirmation_token": "SECRET", "summary": {"cap": 100}}
            return {}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(aristotle, "_post", fake_post):
            b = Path(d) / "b.tar.gz"
            b.write_bytes(b"x")
            r = aristotle.prepare(b, "n", 100, base="http://agent")
        self.assertFalse(any(u.endswith("/api/runs/submit") for u in calls))
        self.assertIn("http://agent/api/bundles/b1/prover-first", calls)
        self.assertNotIn("SECRET", json.dumps(r))
        self.assertEqual(r["status"], "PREPARED, NOT SUBMITTED")

    def test_prepare_stops_when_prover_closed_everything(self):
        def fake_post(url, body=None, files=None):
            if url.endswith("/upload"):
                return {"bundle_id": "b1"}
            if url.endswith("/prover-first"):
                return {"closed": [{"lemma": "t"}], "remaining": [], "files": [{"holes_before": ["t"]}]}
            if url.endswith("/scan"):
                return {"clean": True}
            raise AssertionError("must not reach submit/prepare")
        with tempfile.TemporaryDirectory() as d, mock.patch.object(aristotle, "_post", fake_post):
            b = Path(d) / "b.tar.gz"
            b.write_bytes(b"x")
            self.assertEqual(aristotle.prepare(b, "n", 100, base="http://agent")["status"], "NOTHING LEFT FOR ARISTOTLE")


class TestClef(unittest.TestCase):
    def test_devnet_only(self):
        self.assertEqual(clef.lean_report_payload({}, "P", "devnet")["cluster"], "devnet")
        with self.assertRaises(SystemExit):
            clef.lean_report_payload({}, "P", "mainnet-beta")


class TestServer(unittest.TestCase):
    def setUp(self):
        from clawd_forge import server
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name)
        (self.work / "done").mkdir()
        (self.work / "done" / "forge-report.json").write_text(json.dumps({"overall": "PROVED", "target": "rust"}))

        def runner(project, do_prove, bytecode, log):
            log("ran", project.name)
            return {"overall": "PASSED"}
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(self.work, server.Jobs(), runner=runner))
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def tearDown(self):
        self.httpd.shutdown()
        self.tmp.cleanup()

    def _get(self, p):
        with urllib.request.urlopen(self.base + p) as r:
            return json.load(r)

    def _post(self, p, body):
        req = urllib.request.Request(self.base + p, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:
            return json.load(r)

    def test_health_has_no_key(self):
        h = self._get("/api/health")
        self.assertIn("openrouter_key_present", h)
        self.assertNotIn("OPENROUTER_API_KEY", json.dumps(h))

    def test_runs_and_report(self):
        self.assertEqual(self._get("/api/runs")["runs"][0]["overall"], "PROVED")
        self.assertEqual(self._get("/api/runs/done")["overall"], "PROVED")

    def test_run_job(self):
        import time
        jid = self._post("/api/run", {"name": "done"})["job"]
        for _ in range(50):
            j = self._get(f"/api/jobs/{jid}")
            if j["status"] != "running":
                break
            time.sleep(0.05)
        self.assertEqual(j["overall"], "PASSED")

    def test_rejects_path_tricks(self):
        with self.assertRaises(urllib.error.HTTPError):
            self._post("/api/run", {"name": "../etc"})

    def test_generate_mock(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            r = self._post("/api/generate", {"name": "gen1", "target": "rust", "mock": True})
        self.assertEqual(r["manifest"]["generator"], "mock")


if __name__ == "__main__":
    unittest.main()
