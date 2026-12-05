"""clawd-forge CLI."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="clawd-forge", description="Generate, prove and verify Solana programs with Lean 4.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("new", help="generate a program + Lean spec from a prompt")
    g.add_argument("out")
    g.add_argument("-p", "--prompt", default="A vault: anyone deposits, only the authority withdraws, no overflow.")
    g.add_argument("--target", choices=["rust", "lean-svm"], default="rust")
    g.add_argument("--template", default="vault", help="rust: vault | risk_vault; lean-svm: vault | program")
    g.add_argument("--with-proofs", action="store_true", help="rust: keep the template's reference proofs")
    g.add_argument("--mock", action="store_true", help="never call the LLM")

    r = sub.add_parser("run", help="prove + verify a generated project; writes forge-report.json + FORGE-REPORT.md")
    r.add_argument("project")
    r.add_argument("--no-prove", action="store_true")
    r.add_argument("--bytecode", action="store_true", help="lean-svm: run `sos prove` (refine_auto); needs RAM")
    r.add_argument("--oracle", action="store_true", help="also run solanaOS-lean's differential oracle")

    d = sub.add_parser("demo", help="new + run in one go")
    d.add_argument("out")
    d.add_argument("--target", choices=["rust", "lean-svm"], default="rust")
    d.add_argument("--template", default="vault")
    d.add_argument("--mock", action="store_true")
    d.add_argument("--bytecode", action="store_true")

    a = sub.add_parser("aristotle-bundle", help="prepare (never submit) an Aristotle bundle + cap plan")
    a.add_argument("out")
    a.add_argument("sources", nargs="+")
    a.add_argument("--prompt-file", required=True)
    a.add_argument("--cap", type=int, default=300)
    a.add_argument("--name", default="forge")

    s = sub.add_parser("serve", help="HTTP API for the web page (127.0.0.1)")
    s.add_argument("--port", type=int, default=8787)
    s.add_argument("--workdir", default="forge-runs")

    sub.add_parser("doctor", help="what is installed / pinned / configured (never prints keys)")

    a_ = ap.parse_args(argv)
    if a_.cmd in ("new", "demo"):
        from .generate import generate
        m = generate(getattr(a_, "prompt", None) or "A vault: anyone deposits, only the authority withdraws, no overflow.",
                     Path(a_.out), a_.target, a_.template, with_proofs=getattr(a_, "with_proofs", False),
                     use_llm=not a_.mock)
        print(json.dumps({k: m[k] for k in ("name", "target", "template", "generator")}, indent=2))
        if a_.cmd == "new":
            return 0
        a_.project, a_.no_prove, a_.oracle = a_.out, False, False
    if a_.cmd in ("run", "demo"):
        from .pipeline import run
        rep = run(Path(a_.project), do_prove=not a_.no_prove, bytecode=a_.bytecode, oracle=a_.oracle)
        print((Path(a_.project) / "FORGE-REPORT.md").read_text())
        return 0 if rep["overall"] not in ("FAILED",) else 1
    if a_.cmd == "aristotle-bundle":
        from .aristotle import bundle
        plan = bundle([Path(x) for x in a_.sources], Path(a_.out), Path(a_.prompt_file).read_text(), a_.cap, a_.name)
        print(json.dumps({k: plan[k] for k in ("bundle", "bundle_sha256", "file_count", "proposed_cap_credits", "status")}, indent=2))
        return 0
    if a_.cmd == "serve":
        from .server import serve
        serve(a_.port, Path(a_.workdir))
        return 0
    if a_.cmd == "doctor":
        import shutil
        from . import llm
        from .paths import REPOS, lsc_bin, pinned_rev, sos_bin
        info = {"openrouter_key_present": llm.key_present(), "openrouter_model": llm.model_name(),
                "tools": {t: bool(shutil.which(t)) for t in ("lake", "cargo", "cargo-build-sbf", "node")},
                "sos": sos_bin().exists(), "lsc_built": lsc_bin().exists(),
                "pins": {r: pinned_rev(r) for r in REPOS}}
        print(json.dumps(info, indent=2))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
