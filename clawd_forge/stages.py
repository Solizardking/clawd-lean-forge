"""Build / test / check stages. Each returns {"verdict": ..., ...} and wraps a tool from a pinned repo."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from .paths import lsc_bin, sos_bin, sos_dir, vendor
from .verdicts import FAILED, NOT_PROVEN, PASSED, PROVED, SKIPPED


def _run(cmd, cwd, timeout=1800, env=None) -> tuple[int, str, float]:
    t0 = time.time()
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env)
        return r.returncode, (r.stdout + r.stderr), round(time.time() - t0, 1)
    except subprocess.TimeoutExpired as e:
        return 124, f"timeout after {timeout}s\n{(e.stdout or '')}", round(time.time() - t0, 1)
    except FileNotFoundError as e:
        return 127, str(e), 0.0


def tail(s: str, n: int = 25) -> str:
    return "\n".join(s.strip().splitlines()[-n:])


# ------------------------------------------------------------------ Rust

def cargo_test(program: Path) -> dict:
    if not shutil.which("cargo"):
        return {"verdict": SKIPPED, "reason": "cargo not installed"}
    rc, out, t = _run(["cargo", "test", "--quiet"], program)
    m = re.findall(r"test result: ok\. (\d+) passed", out)
    return {"verdict": PASSED if rc == 0 else FAILED, "tests_passed": sum(map(int, m)), "seconds": t,
            "cmd": "cargo test", "log": tail(out)}


def cargo_build_sbf(program: Path) -> dict:
    tool = shutil.which("cargo-build-sbf")
    if not tool:
        return {"verdict": SKIPPED, "reason": "cargo-build-sbf (Solana platform tools) not installed"}
    rc, out, t = _run([tool], program)
    so = sorted((program / "target/deploy").glob("*.so")) if rc == 0 else []
    res = {"verdict": PASSED if rc == 0 and so else FAILED, "seconds": t, "cmd": "cargo-build-sbf", "log": tail(out, 8)}
    if so:
        import hashlib
        b = so[0].read_bytes()
        res.update(so=str(so[0].relative_to(program)), size=len(b), sha256=hashlib.sha256(b).hexdigest())
    return res


# ------------------------------------------------------------------ Lean (lake)

def lake_build(spec: Path) -> dict:
    rc, out, t = _run(["lake", "build"], spec)
    return {"verdict": PASSED if rc == 0 else FAILED, "seconds": t, "log": tail(out, 15)}


# ------------------------------------------------------------------ SolanaOS Kit (lean-svm -> sBPF)

def _sos(args, proj: Path, timeout=3600) -> tuple[int, str, float]:
    return _run(["sh", str(sos_bin()), *args], proj, timeout=timeout)


def sos_build(proj: Path) -> dict:
    rc, out, t = _sos(["build"], proj)
    m = re.search(r"(build/\S+\.so): (\d+) bytes, sha256 ([0-9a-f]{64})", out)
    res = {"verdict": PASSED if rc == 0 else FAILED, "seconds": t, "cmd": "sos build (lake build + lean-svm)",
           "log": tail(out, 12)}
    if m:
        res.update(so=m.group(1), size=int(m.group(2)), sha256=m.group(3))
    return res


def sos_test(proj: Path) -> dict:
    rc, out, t = _sos(["test"], proj)
    oks = len(re.findall(r"(?m)^ok ", out))
    return {"verdict": PASSED if rc == 0 else FAILED, "litesvm_ok_lines": oks, "seconds": t,
            "cmd": "sos test (LiteSVM, Agave runtime)", "log": tail(out, 30)}


def sos_prove(proj: Path, timeout=2400) -> dict:
    """`sos prove --json`: source axioms + refine_auto on the compiled bytes. Memory-hungry: off by default."""
    import json
    rc, out, t = _sos(["prove", "--json"], proj, timeout=timeout)
    st = proj / "build/prove/status.json"
    data = json.loads(st.read_text()) if st.exists() else {}
    bc = (data.get("bytecode") or {}).get("status")
    verdict = PROVED if bc == "PROVEN" else (NOT_PROVEN if data else FAILED)
    return {"verdict": verdict, "seconds": t, "status": data, "source_ok": (data.get("source") or {}).get("ok"),
            "log": tail(out, 10)}


# ------------------------------------------------------------------ lsc native (lean-solana-client)

def lsc_native(src: Path, out_dir: Path) -> dict:
    lsc = lsc_bin()
    if not lsc.exists():
        return {"verdict": SKIPPED, "reason": f"lsc not built ({lsc}); run: (cd vendor/lean-solana-client && lake build lsc)"}
    out_dir.mkdir(parents=True, exist_ok=True)
    elf = out_dir / "forge-native"
    rc, out, t = _run([str(lsc), "build", str(elf.resolve()), str(src.resolve())], vendor("lean-solana-client"))
    if rc != 0:
        return {"verdict": FAILED, "stage": "lsc build", "log": tail(out)}
    rc2, out2, t2 = _run([str(elf)], out_dir, timeout=60)
    head = elf.read_bytes()[:20]
    return {"verdict": PASSED if rc2 == 0 else FAILED, "elf": str(elf), "size": elf.stat().st_size,
            "static_no_libc": head[:4] == b"\x7fELF", "output": out2.strip(), "seconds": round(t + t2, 1),
            "cmd": "lsc build (Lean -> x86-64 static ELF, own backend)"}


# ------------------------------------------------------------------ solanaOS-lean semantics

# solanaOS-lean's Sbpf/ models (SBPF v0/v1): ALU64 add/sub/mul/div/mod (imm+reg), mov64, lddw, exit.
SOLANAOS_MODELED_ALU64 = {0x00: "add", 0x10: "sub", 0x20: "mul", 0x30: "div", 0x90: "mod", 0xb0: "mov"}


def semantics_coverage(so: Path) -> dict:
    """Decode the ELF with SolanaOS Kit's spec-gen.mjs (the decoder `sos prove` uses), then count which
    instructions fall inside solanaOS-lean's executable sBPF semantics today."""
    gen = sos_dir() / "scripts/spec-gen.mjs"
    if not shutil.which("node") or not gen.exists():
        return {"verdict": SKIPPED, "reason": "node or spec-gen.mjs missing"}
    rc, out, _ = _run(["node", str(gen), str(so), "forge"], so.parent)
    if rc != 0:
        return {"verdict": FAILED, "log": tail(out)}
    insns = re.findall(r"(?m)^\s+\.(\w+)(.*?),?$", out.split("insns_eq")[0])
    total = covered = 0
    by_kind: dict[str, int] = {}
    uncovered: dict[str, int] = {}
    for kind, rest in insns:
        if kind not in ("alu", "lddw", "exit", "jmp", "ja", "load", "store", "call", "syscall", "bad", "callx"):
            continue
        if kind == "bad":  # second slot of lddw
            continue
        total += 1
        by_kind[kind] = by_kind.get(kind, 0) + 1
        ok = kind in ("lddw", "exit")
        if kind == "alu":
            m = re.match(r"\s+(true|false)\s+(0x[0-9a-f]+)", rest)
            ok = bool(m) and m.group(1) == "true" and int(m.group(2), 16) in SOLANAOS_MODELED_ALU64
        if ok:
            covered += 1
        else:
            label = kind if kind != "alu" else "alu(other: 32-bit/shift/bitwise/neg)"
            uncovered[label] = uncovered.get(label, 0) + 1
    pct = round(100.0 * covered / total, 1) if total else 0.0
    return {"verdict": PASSED, "instructions": total, "inside_solanaOS_lean_semantics": covered, "percent": pct,
            "by_kind": by_kind, "outside_model": uncovered,
            "note": "coverage report, not a proof: solanaOS-lean models ALU64 + mov64 + lddw + exit today"}


def solanaos_oracle(n: int = 200, seed: int = 1, work: Path | None = None) -> dict:
    """solanaOS-lean's differential oracle (Lean sBPF semantics vs solana-sbpf), run into our own work dir so
    the submodule's RESULTS.md is never touched."""
    root = vendor("solanaOS-lean")
    exe, diff = root / ".lake/build/bin/sbpf-oracle", root / "oracle/sbpf-diff/target/release/sbpf-diff"
    if not exe.exists() or not diff.exists():
        return {"verdict": SKIPPED, "reason": "build first: (cd vendor/solanaOS-lean && lake build sbpf-oracle && "
                                              "cargo build --release --manifest-path oracle/sbpf-diff/Cargo.toml)"}
    work = work or Path(os.environ.get("TMPDIR", "/tmp")) / "forge-oracle"
    (work / "regressions").mkdir(parents=True, exist_ok=True)
    rc, out, _ = _run([str(exe), "selftest"], root, timeout=300)
    if rc != 0:
        return {"verdict": FAILED, "stage": "selftest", "log": tail(out)}
    rc, cases, _ = _run([str(exe), "gen", str(n), str(seed)], root, timeout=300)
    p = subprocess.run([str(diff), str(exe), str(work / "regressions")], input=cases, capture_output=True, text=True,
                       timeout=900)
    return {"verdict": PASSED if p.returncode == 0 else FAILED, "cases_per_family": n, "seed": seed,
            "table": p.stdout.strip()[-2500:]}
