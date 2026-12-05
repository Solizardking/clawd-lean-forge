"""Clef (vendor/clef-programs) reads a stored `sos prove --json` report per program (`lean_proofs` in its state
loader; POST /api/lean-report, admin). This writes that exact payload. Posting is opt-in, admin-token only,
and refuses mainnet; the forge never posts on its own."""
from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path


def lean_report_payload(status: dict, program_id: str, cluster: str = "devnet") -> dict:
    if cluster not in ("devnet", "clawd"):
        raise SystemExit("devnet / clawd chain only")
    return {"program_id": program_id, "cluster": cluster, "report": status}


def write_payload(status: dict, program_id: str, out: Path, cluster: str = "devnet") -> Path:
    out.write_text(json.dumps(lean_report_payload(status, program_id, cluster), indent=2) + "\n")
    return out


def post(payload_file: Path, base: str | None = None) -> dict:
    base = (base or os.environ.get("CLEF_URL") or "").rstrip("/")
    token = os.environ.get("CLEF_ADMIN_TOKEN")
    if not base or not token:
        raise SystemExit("CLEF_URL and CLEF_ADMIN_TOKEN are required to post (admin endpoint)")
    req = urllib.request.Request(f"{base}/api/lean-report", data=payload_file.read_bytes(), method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)
