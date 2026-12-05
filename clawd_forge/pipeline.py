"""generate -> spec -> prove -> verify -> report, with exact verdicts per stage."""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from . import llm as llm_mod
from . import prove as prove_mod
from . import stages
from .verdicts import FAILED, NOT_PROVEN, PROVED, SKIPPED, SORRY, lean_verdict


def _lean_stage(spec_root: Path, spec_file: Path, do_prove: bool, model, log) -> dict:
    pre = prove_mod.verify_path(spec_root)
    res = {"before": {k: pre.get(k) for k in ("verified", "build_ok", "source_holes", "theorems", "verdict")}}
    if pre.get("build_ok") and not pre.get("verified") and pre.get("source_holes") and do_prove:
        orig = spec_file.with_suffix(".lean.orig")
        shutil.copy(spec_file, orig)
        rep = prove_mod.prove_file(spec_file, model=model, log=log)
        res["prover"] = {"model": rep.get("model"), "holes": [
            {"theorem": h.get("theorem"), "solved": h.get("solved"), "source": h.get("source"),
             "proof": " ; ".join(h.get("steps") or [])[:200]} for h in rep.get("results", rep.get("holes", []))]}
        post = prove_mod.verify_path(spec_root)
        res["original_kept_at"] = orig.name
    else:
        post = pre
    res["after"] = {k: post.get(k) for k in ("verified", "build_ok", "source_holes", "sorry_warnings", "theorems",
                                              "axioms", "with_sorry", "verdict", "reasons")}
    res["verdict"] = lean_verdict(post)
    return res


def run(project: Path, do_prove: bool = True, bytecode: bool = False, oracle: bool = False, log=print,
        llm_client=None) -> dict:
    project = Path(project).resolve()
    man = json.loads((project / "forge.json").read_text())
    model = prove_mod.choose_model(llm_client) if do_prove else None
    t0 = time.time()
    st: dict[str, dict] = {}
    if man["target"] == "rust":
        if man.get("spec"):
            log("[forge] spec: lean-prover verify / prove")
            st["lean_spec"] = _lean_stage(project / man["spec"], project / man["spec"] / "Spec.lean", do_prove, model, log)
        log("[forge] program: cargo test")
        st["cargo_test"] = stages.cargo_test(project / man["program"])
        log("[forge] program: cargo-build-sbf")
        st["sbf_build"] = stages.cargo_build_sbf(project / man["program"])
        if man.get("native"):
            log("[forge] native: lsc")
            st["lsc_native"] = stages.lsc_native(project / man["native"], project / "build")
        so = st["sbf_build"].get("so")
        so_path = project / man["program"] / so if so else None
    else:  # lean-svm
        log("[forge] sos build (lake build + lean-svm -> sBPF)")
        st["sos_build"] = stages.sos_build(project)
        if st["sos_build"]["verdict"] != FAILED:
            log("[forge] source theorems: lean-prover verify / prove")
            st["lean_spec"] = _lean_stage(project, project / "Program.lean", do_prove, model, log)
            log("[forge] sos test (LiteSVM)")
            st["litesvm"] = stages.sos_test(project)
        so = st["sos_build"].get("so")
        so_path = project / so if so else None
        if bytecode:
            log("[forge] sos prove (refine_auto on the ELF; memory-hungry)")
            st["bytecode"] = stages.sos_prove(project)
        else:
            st["bytecode"] = {"verdict": SKIPPED, "reason": "pass --bytecode to run `sos prove` (refine_auto)"}
    if so_path and so_path.exists():
        log("[forge] solanaOS-lean semantics coverage")
        st["semantics"] = stages.semantics_coverage(so_path)
    if oracle:
        log("[forge] solanaOS-lean differential oracle")
        st["oracle"] = stages.solanaos_oracle()
    verdicts = [s.get("verdict") for s in st.values()]
    if FAILED in verdicts:
        overall = FAILED
    elif SORRY in verdicts:
        overall = SORRY
    elif st.get("lean_spec", {}).get("verdict") == PROVED:
        overall = "SPEC PROVED" + ("; BYTECODE PROVED" if st.get("bytecode", {}).get("verdict") == PROVED else
                                   "; BYTECODE NOT_PROVEN" if st.get("bytecode", {}).get("verdict") == NOT_PROVEN else
                                   "; program tested, not proven to refine the spec")
    else:
        overall = "PASSED (tested, nothing proved)"
    report = {"project": man.get("name"), "target": man["target"], "template": man.get("template"),
              "generator": man.get("generator"), "llm": {"openrouter_key_present": llm_mod.key_present(),
                                                         "model": llm_mod.model_name(),
                                                         "usage_this_process": llm_mod.usage_snapshot()},
              "overall": overall, "stages": st, "pins": man.get("pins"), "seconds": round(time.time() - t0, 1)}
    (project / "forge-report.json").write_text(json.dumps(report, indent=2) + "\n")
    (project / "FORGE-REPORT.md").write_text(render_md(report))
    return report


def render_md(r: dict) -> str:
    lines = [f"# Forge report: {r['project']}", "", f"**Overall: {r['overall']}**", "",
             f"target `{r['target']}` · template `{r.get('template')}` · generator `{r.get('generator')}` · "
             f"OpenRouter key present: {r['llm']['openrouter_key_present']} ({r['llm']['model']})", "",
             "| stage | verdict | detail |", "|---|---|---|"]
    for name, s in r["stages"].items():
        d = ""
        if name == "lean_spec":
            a = s.get("after", {})
            d = f"{a.get('theorems')} theorems audited, {a.get('source_holes')} holes; axioms {a.get('axioms')}"
            if s.get("prover"):
                solved = sum(1 for h in s["prover"]["holes"] if h["solved"])
                d += f"; prover ({s['prover']['model']}) closed {solved}/{len(s['prover']['holes'])}"
        elif "tests_passed" in s:
            d = f"{s['tests_passed']} tests passed"
        elif "sha256" in s:
            d = f"{s.get('size')} B, sha256 {s['sha256'][:16]}…"
        elif name == "lsc_native":
            d = s.get("output") or s.get("reason", "")
        elif name == "semantics":
            d = f"{s.get('inside_solanaOS_lean_semantics')}/{s.get('instructions')} instructions ({s.get('percent')}%) inside solanaOS-lean's model"
        elif name == "bytecode":
            d = s.get("reason") or (s.get("status", {}).get("bytecode") or {}).get("reason", "")
        elif name == "litesvm":
            d = f"{s.get('litesvm_ok_lines')} LiteSVM checks ok"
        lines.append(f"| {name} | {s.get('verdict')} | {str(d).replace('|', '/')[:200]} |")
    u = r["llm"].get("usage_this_process") or {}
    if u.get("calls"):
        lines += ["", f"LLM usage (this process): {u['calls']} calls, {u['prompt_tokens']} prompt + {u['completion_tokens']} "
                  f"completion tokens ({u['reasoning_tokens']} reasoning), ${u['cost_usd']:.4f}"]
    lines += ["", "Tests are evidence, not proof. PROVED means the Lean kernel checked it with only propext, "
              "Classical.choice and Quot.sound.", ""]
    return "\n".join(lines)
