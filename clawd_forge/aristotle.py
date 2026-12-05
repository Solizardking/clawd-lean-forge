"""Optional Aristotle backend, through aristotle-agent (vendor/aristotle-agent) only.

This module never spends credits. It can:
  * `bundle()`  build a submission bundle offline: spec + pinned sources + PROMPT + sha256 manifest + cap plan;
  * `prepare()` call a running aristotle-agent backend (ARISTOTLE_AGENT_URL) for upload -> secret scan ->
                /api/runs/submit/prepare, which returns aristotle-agent's own confirmation summary and a one-time
                token. It stops there. The submit itself (/api/runs/submit with that token) is left to the dev,
                in aristotle-agent's UI, under its CreditGate (default cap 300, max 5000) and per-project OK.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import tarfile
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_CAP, MAX_CAP = 300, 5000
SKIP = {"target", ".lake", ".git", "node_modules", "build", ".forge"}
SECRET_HINTS = ("keypair", "id.json", ".env", "secret", "private")


def _files(root: Path):
    for p in sorted(root.rglob("*")):
        if p.is_file() and not (set(p.relative_to(root).parts) & SKIP):
            if any(h in p.name.lower() for h in SECRET_HINTS):
                raise SystemExit(f"refusing to bundle a file that looks like a secret: {p}")
            yield p


def bundle(sources: list[Path], out: Path, prompt: str, cap: int = DEFAULT_CAP, name: str = "forge") -> dict:
    if not 0 < cap <= MAX_CAP:
        raise SystemExit(f"cap must be in 1..{MAX_CAP} (aristotle-agent CreditGate)")
    out.mkdir(parents=True, exist_ok=True)
    buf, manifest = io.BytesIO(), []
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for src in sources:
            src = Path(src)
            for f in _files(src):
                arc = f"{src.name}/{f.relative_to(src)}"
                tar.add(f, arcname=arc)
                manifest.append({"path": arc, "sha256": hashlib.sha256(f.read_bytes()).hexdigest()})
        pb = prompt.encode()
        for fname in ("PROMPT.txt", "PROMPT.md"):  # aristotle-agent reads PROMPT.txt
            ti = tarfile.TarInfo(fname)
            ti.size = len(pb)
            tar.addfile(ti, io.BytesIO(pb))
    data = buf.getvalue()
    (out / f"{name}.tar.gz").write_bytes(data)
    plan = {"name": name, "bundle": f"{name}.tar.gz", "bundle_sha256": hashlib.sha256(data).hexdigest(),
            "files": manifest, "file_count": len(manifest), "proposed_cap_credits": cap, "cancel_at_cap": True,
            "status": "PREPARED, NOT SUBMITTED: needs the dev's explicit OK on the cap and a per-project OK in "
                      "aristotle-agent before anything is uploaded to Harmonic"}
    (out / f"{name}.plan.json").write_text(json.dumps(plan, indent=2) + "\n")
    return plan


def _post(url: str, body: dict | None = None, files: dict | None = None) -> dict:
    if files:
        boundary = "forgeboundary7d1"
        parts = []
        for field, (fname, blob) in files.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{field}"; filename="{fname}"\r\n'
                         f"Content-Type: application/gzip\r\n\r\n".encode() + blob + b"\r\n")
        payload = b"".join(parts) + f"--{boundary}--\r\n".encode()
        headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
    else:
        payload, headers = json.dumps(body or {}).encode(), {"Content-Type": "application/json"}
    tok = os.environ.get("ARISTOTLE_AGENT_TOKEN")
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    with urllib.request.urlopen(urllib.request.Request(url, data=payload, headers=headers, method="POST"), timeout=120) as r:
        return json.load(r)


def prepare(bundle_path: Path, name: str, cap: int = DEFAULT_CAP, base: str | None = None) -> dict:
    """upload -> scan -> submit/prepare on aristotle-agent. Never calls /api/runs/submit."""
    base = (base or os.environ.get("ARISTOTLE_AGENT_URL") or "").rstrip("/")
    if not base:
        return {"status": "SKIPPED", "reason": "ARISTOTLE_AGENT_URL not set (aristotle-agent backend)"}
    if not 0 < cap <= MAX_CAP:
        raise SystemExit(f"cap must be in 1..{MAX_CAP}")
    up = _post(f"{base}/api/bundles/upload", files={"file": (bundle_path.name, bundle_path.read_bytes())})
    bid = up.get("bundle_id")
    scan = _post(f"{base}/api/bundles/{bid}/scan")
    # aristotle-agent PR #5 (merged): our own prover runs first on every Lean file with `sorry`; Aristotle is only
    # asked about the lemmas it could not close. Free: no Harmonic call, no credits.
    try:
        pf = _post(f"{base}/api/bundles/{bid}/prover-first")
    except urllib.error.HTTPError as e:
        pf = {"status": "prover-first failed", "http": e.code}
    if pf.get("closed") is not None and not pf.get("remaining") and any(f.get("holes_before") for f in pf.get("files", [])):
        return {"status": "NOTHING LEFT FOR ARISTOTLE", "bundle_id": bid, "scan": scan, "prover_first": pf}
    prep = _post(f"{base}/api/runs/submit/prepare", {"bundle_id": bid, "name": name, "cap_credits": cap,
                                                     "cancel_at_cap": True, "questions": True, "scope": "full"})
    prep.pop("confirmation_token", None)  # the token is for the dev's own confirm step, not for this tool
    return {"status": "PREPARED, NOT SUBMITTED", "bundle_id": bid, "scan": scan, "prover_first": pf,
            "summary": prep.get("summary")}
