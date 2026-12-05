"""Local HTTP API for the web page. stdlib only, binds 127.0.0.1, holds no keys and signs nothing.

GET  /api/health                 doctor info (key presence only, never the key)
GET  /api/runs                   projects under the workdir with their overall verdict
GET  /api/runs/<name>            forge-report.json
GET  /api/flagship               bunker-mode REQUIREMENTS.md (R1-R8 table)
POST /api/generate               {prompt, target, template, with_proofs, mock, name?} -> manifest
POST /api/run                    {name, prove?, bytecode?} -> {job}; GET /api/jobs/<id> for status
"""
from __future__ import annotations

import json
import re
import threading
import traceback
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import llm
from .paths import ROOT

NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,40}$")
ALLOWED_ORIGINS = {"http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:4173"}
MAX_BODY = 64 * 1024


class Jobs:
    def __init__(self) -> None:
        self._j: dict[str, dict] = {}
        self._lock = threading.Lock()

    def start(self, fn, *args) -> str:
        jid = uuid.uuid4().hex[:12]
        with self._lock:
            self._j[jid] = {"id": jid, "status": "running", "log": []}

        def work():
            def log(*a):
                with self._lock:
                    self._j[jid]["log"] = (self._j[jid]["log"] + [" ".join(map(str, a))])[-200:]
            try:
                res = fn(*args, log=log)
                with self._lock:
                    self._j[jid].update(status="done", overall=res.get("overall"))
            except Exception as e:  # noqa: BLE001
                with self._lock:
                    self._j[jid].update(status="error", error=f"{type(e).__name__}: {e}")
                traceback.print_exc()
        threading.Thread(target=work, daemon=True).start()
        return jid

    def get(self, jid: str) -> dict | None:
        with self._lock:
            j = self._j.get(jid)
            return dict(j) if j else None


def make_handler(workdir: Path, jobs: Jobs, runner=None, generator=None):
    workdir.mkdir(parents=True, exist_ok=True)

    def _runner(project, do_prove, bytecode, log):
        from .pipeline import run
        return run(project, do_prove=do_prove, bytecode=bytecode, log=log)

    def _generator(**kw):
        from .generate import generate
        return generate(**kw)

    runner = runner or _runner
    generator = generator or _generator

    class H(BaseHTTPRequestHandler):
        server_version = "clawd-lean-forge"

        def log_message(self, fmt, *args):  # quieter
            pass

        def _cors(self):
            o = self.headers.get("Origin")
            if o in ALLOWED_ORIGINS:
                self.send_header("Access-Control-Allow-Origin", o)
                self.send_header("Vary", "Origin")
                self.send_header("Access-Control-Allow-Headers", "content-type")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

        def _send(self, code: int, obj) -> None:
            body = (obj if isinstance(obj, str) else json.dumps(obj, indent=1)).encode()
            self.send_response(code)
            self.send_header("Content-Type", "text/markdown; charset=utf-8" if isinstance(obj, str) else "application/json")
            self.send_header("Content-Length", str(len(body)))
            self._cors()
            self.end_headers()
            self.wfile.write(body)

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                raise ValueError("body too large")
            return json.loads(self.rfile.read(n) or b"{}")

        def do_OPTIONS(self):
            self.send_response(204)
            self._cors()
            self.end_headers()

        def do_GET(self):
            p = self.path.split("?")[0].rstrip("/")
            if p == "/api/health":
                return self._send(200, {"ok": True, "openrouter_key_present": llm.key_present(),
                                        "openrouter_model": llm.model_name(), "network": "devnet"})
            if p == "/api/runs":
                out = []
                for d in sorted(workdir.iterdir()):
                    f = d / "forge-report.json"
                    if f.exists():
                        r = json.loads(f.read_text())
                        out.append({"name": d.name, "overall": r.get("overall"), "target": r.get("target")})
                return self._send(200, {"runs": out})
            m = re.fullmatch(r"/api/runs/([a-z0-9_]+)", p)
            if m and NAME_RE.match(m.group(1)):
                f = workdir / m.group(1) / "forge-report.json"
                return self._send(200, json.loads(f.read_text())) if f.exists() else self._send(404, {"error": "no report"})
            m = re.fullmatch(r"/api/jobs/([0-9a-f]{12})", p)
            if m:
                j = jobs.get(m.group(1))
                return self._send(200, j) if j else self._send(404, {"error": "no job"})
            if p == "/api/flagship":
                f = ROOT / "examples" / "bunker-mode" / "REQUIREMENTS.md"
                return self._send(200, f.read_text()) if f.exists() else self._send(404, {"error": "missing"})
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            p = self.path.split("?")[0].rstrip("/")
            try:
                b = self._body()
            except (ValueError, json.JSONDecodeError) as e:
                return self._send(400, {"error": str(e)})
            if p == "/api/generate":
                name = b.get("name") or "p_" + uuid.uuid4().hex[:8]
                target, template = b.get("target", "rust"), b.get("template", "vault")
                if not NAME_RE.match(name) or target not in ("rust", "lean-svm") or template not in ("vault", "risk_vault", "program"):
                    return self._send(400, {"error": "bad name/target/template"})
                out = workdir / name
                if out.exists():
                    return self._send(409, {"error": "exists"})
                prompt = str(b.get("prompt") or "")[:4000] or "A vault: anyone deposits, only the authority withdraws."
                m = generator(prompt=prompt, out=out, target=target, template=template, name=name,
                              with_proofs=bool(b.get("with_proofs")), use_llm=not b.get("mock", True))
                return self._send(200, {"name": name, "manifest": m})
            if p == "/api/run":
                name = b.get("name", "")
                if not NAME_RE.match(name) or not (workdir / name).is_dir():
                    return self._send(404, {"error": "no such project"})
                jid = jobs.start(runner, workdir / name, bool(b.get("prove", True)), bool(b.get("bytecode", False)))
                return self._send(202, {"job": jid})
            return self._send(404, {"error": "not found"})

    return H


def serve(port: int, workdir: Path, host: str = "127.0.0.1") -> None:
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("clawd-lean-forge serve binds loopback only")
    httpd = ThreadingHTTPServer((host, port), make_handler(workdir, Jobs()))
    print(f"clawd-lean-forge API on http://{host}:{port} (workdir {workdir})")
    httpd.serve_forever()
