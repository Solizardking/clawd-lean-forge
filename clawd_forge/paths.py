"""Where the pinned repos live. Every one is a git submodule under vendor/ (see .gitmodules); any of them can be
pointed elsewhere with FORGE_<NAME> (e.g. FORGE_LEAN_PROVER=/path/to/lean-prover)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ROOT / "vendor"
TEMPLATES = Path(__file__).resolve().parent / "templates"

REPOS = (
    "lean-prover", "lean-solana-client", "solana-os-lean-programs", "solanaOS-lean", "aristotle-agent",
    "clef-programs", "leanclient", "bunker-mode", "harmonic-grant",
)


def vendor(name: str) -> Path:
    env = "FORGE_" + name.upper().replace("-", "_")
    return Path(os.environ.get(env) or (VENDOR / name))


def sos_dir() -> Path:
    return vendor("lean-solana-client") / "sos"


def sos_bin() -> Path:
    return sos_dir() / "bin" / "sos"


def lsc_bin() -> Path:
    return Path(os.environ.get("FORGE_LSC") or (vendor("lean-solana-client") / ".lake" / "build" / "bin" / "lsc"))


def pinned_rev(name: str) -> str | None:
    p = vendor(name)
    try:
        return subprocess.run(["git", "-C", str(p), "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def use_vendor_python(name: str) -> bool:
    """Put a vendored Python package on sys.path (lean-prover, aristotle-agent). True if it is there."""
    p = vendor(name)
    if not p.is_dir():
        return False
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
    return True
