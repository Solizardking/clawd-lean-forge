"""Generate a project: a Solana program plus its Lean 4 spec.

Targets
  lean-svm  The program *is* Lean (a SolanaM do-block) compiled to sBPF by lean-svm through SolanaOS Kit
            (vendor/lean-solana-client/sos, via its own `sos new`). Source theorems sit next to the code and
            `sos prove` tries to prove the compiled bytes refine the source. Templates: `vault`, `program`.
            Few-shot examples for the LLM come from vendor/solana-os-lean-programs (Airdrop.lean).
  rust      A native Rust program (solana-program) plus a Lean model of its state machine with the safety
            theorems, linked by one test-vector table rendered into Lean, Rust and an lsc native check.
            Templates: `vault` (ours), `risk_vault` (aristotle-agent's codegen, the Aristotle path's target).

Generators: `openrouter` when OPENROUTER_API_KEY is set (reasoning on, reasoning_details preserved), else `mock`
(the template, unchanged, prompt recorded; deterministic, used by the tests).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import llm as llm_mod
from .paths import TEMPLATES, pinned_rev, sos_bin, use_vendor_python, vendor

SORRY_BODY = ":= by\n  sorry\n"


def _vectors(tdir: Path) -> list[list[int]]:
    return json.loads((tdir / "vectors.json").read_text())["vectors"]


def render_vectors_lean(vs) -> str:
    return "  [ " + "\n  , ".join(f"({o}, {a}, {b}, {k}, {m}, ({t}, {v}))" for o, a, b, k, m, t, v in vs) + " ]"


def render_vectors_rust(vs) -> str:
    return "\n".join(f"    ({o}, {a}, {b}, {k}, {m}, ({t}, {v}))," for o, a, b, k, m, t, v in vs)


def render_vectors_lsc(vs) -> str:
    return "\n    + ".join(f"chk {o} {a} {b} {k} {m} {t} {v}" for o, a, b, k, m, t, v in vs)


def strip_proofs(theorems: str) -> str:
    """Keep every theorem/lemma statement, replace every proof (tactic block or term) with `sorry`."""
    out = []
    for b in re.split(r"(?m)^(?=(?:theorem|lemma) )", theorems):
        if re.match(r"(?:theorem|lemma) ", b) and ":=" in b:
            tail = b[b.index(":="):]
            after = re.search(r"\n(?=\S)", tail)  # the next top-level line ends this declaration
            rest = tail[after.start():] if after else "\n"
            b = b[: b.index(":=")].rstrip() + " " + SORRY_BODY.rstrip("\n") + "\n\n" + rest.lstrip("\n")
        out.append(b)
    return "".join(out)


def _fill(text: str, mapping: dict[str, str]) -> str:
    for k, v in mapping.items():
        text = text.replace("{{" + k + "}}", v)
    return text


def manifest(out: Path, **kw) -> dict:
    pins = {r: pinned_rev(r) for r in ("lean-prover", "lean-solana-client", "solana-os-lean-programs",
                                         "solanaOS-lean", "aristotle-agent")}
    m = {"forge": "clawd-lean-forge", "pins": pins, **kw}
    (out / "forge.json").write_text(json.dumps(m, indent=2) + "\n")
    return m


GEN_SYSTEM_RUST = (
    "You write verifiable Solana program cores. Reply with ONE JSON object only: "
    '{"logic_rs": str, "theorems_lean": str}. logic_rs replaces program/src/logic.rs and must keep its public API '
    "(State, VaultError, deposit, withdraw, VECTORS containing the literal line {{vectors_rust}}, key, run, tests). "
    "theorems_lean: Lean 4 theorems (core Lean only, no Mathlib) about the definitions in the given Spec.lean, "
    "statements only: end each with `:= by sorry` (helper lemmas too); our prover fills the proofs and Lean checks them. "
    "Never use admit, native_decide or axioms. Devnet only; no keys.")


def gen_rust_vault(out: Path, name: str, prompt: str, with_proofs: bool, llm=None) -> dict:
    t = TEMPLATES / "vault"
    vs = _vectors(t)
    theorems = (t / "theorems.lean").read_text()
    generator, logic_rs = "mock", None
    if llm is not None:
        generator = f"openrouter:{llm.model}"
        conv = llm.conversation(GEN_SYSTEM_RUST)
        data = llm_mod.ask_json(conv, f"Task: {prompt}\n\nSpec.lean (definitions fixed):\n```lean\n{(t / 'spec/Spec.lean').read_text()}\n```\n"
                         f"Template theorems:\n```lean\n{theorems}\n```\nTemplate logic.rs:\n```rust\n"
                         f"{(t / 'program/src/logic.rs').read_text()}\n```")
        theorems = data.get("theorems_lean") or theorems
        logic_rs = data.get("logic_rs")
        (out / ".forge").mkdir(parents=True, exist_ok=True)
        (out / ".forge" / "generate-conversation.json").write_text(json.dumps(conv.messages, indent=1))
    if not with_proofs:
        theorems = strip_proofs(theorems)
    m = {"name": name, "title": name.replace("_", " ").title(), "vectors_lean": render_vectors_lean(vs),
         "vectors_rust": render_vectors_rust(vs), "vectors_lsc": render_vectors_lsc(vs),
         "vector_count": str(len(vs)), "theorems": theorems}
    for sub in ("spec", "program", "native"):
        shutil.copytree(t / sub, out / sub, dirs_exist_ok=True)
    if logic_rs:
        (out / "program/src/logic.rs").write_text(logic_rs)
    for f in ("spec/Spec.lean", "spec/lakefile.toml", "program/Cargo.toml", "program/src/lib.rs",
              "program/src/logic.rs", "native/Vectors.lean"):
        (out / f).write_text(_fill((out / f).read_text(), m))
    shutil.copy(t / "vectors.json", out / "vectors.json")
    (out / ".gitignore").write_text("target/\n.lake/\nbuild/\n.forge/\n")
    return manifest(out, target="rust", template="vault", name=name, prompt=prompt, generator=generator,
                    with_reference_proofs=with_proofs, spec="spec", program="program", native="native/Vectors.lean")


def gen_rust_risk_vault(out: Path, name: str, prompt: str) -> dict:
    """aristotle-agent's deterministic risk_vault core (codegen.write_template), unchanged."""
    if not use_vendor_python("aristotle-agent"):
        raise SystemExit("vendor/aristotle-agent missing: git submodule update --init vendor/aristotle-agent")
    from aristotle_solana import codegen  # type: ignore
    crate = Path(codegen.write_template(out / "program", codegen.VaultParams(name=name)))
    return manifest(out, target="rust", template="risk_vault", name=name, prompt=prompt,
                    generator="aristotle-agent:codegen", program=str(crate.relative_to(out)), spec=None,
                    note="Aristotle-path target (SPEC.md + aristotle.toml from aristotle-agent); no Lean spec")


GEN_SYSTEM_LEAN = (
    "You write Solana programs in Lean 4 for lean-svm, using SolanaOS Kit's proven blocks (`import Kit`, `import Sos`). "
    "lean-svm compiles a restricted subset: SolanaM do-blocks of @[inline] helpers, UInt64 arithmetic through Kit's "
    "checked helpers, no recursion. Keep the template's `Program.entrypoint (input : Ptr) : SolanaM Unit` shape and "
    "state a theorem for each instruction, as the template does. Answer with the complete Program.lean in one "
    "```lean block. Never use sorry, admit, native_decide or new axioms; omit a theorem you cannot prove.")


def _examples() -> str:
    p = vendor("solana-os-lean-programs") / "Airdrop.lean"
    if not p.exists():
        return ""
    head = "\n".join(p.read_text().splitlines()[:120])
    return f"Example from solana-os-lean-programs/Airdrop.lean (first 120 lines):\n```lean\n{head}\n```"


def gen_lean_svm(out: Path, name: str, prompt: str, template: str, llm=None) -> dict:
    sos = sos_bin()
    if not sos.exists():
        raise SystemExit(f"{sos} missing: git submodule update --init vendor/lean-solana-client")
    if out.exists():
        raise SystemExit(f"{out} exists")
    out.parent.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "SOS_GIT": "https://github.com/Solizardking/lean-solana-client",
           "SOS_REV": pinned_rev("lean-solana-client") or "master"}
    r = subprocess.run(["sh", str(sos), "new", out.name, template], cwd=out.parent, env=env,
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"sos new failed: {r.stdout}{r.stderr}")
    generator = "mock"
    if llm is not None:
        generator = f"openrouter:{llm.model}"
        src = (out / "Program.lean").read_text()
        (out / "Program.template.lean").write_text(src)
        conv = llm.conversation(GEN_SYSTEM_LEAN)
        reply = conv.ask(f"Task: {prompt}\n\nTemplate Program.lean ({template}):\n```lean\n{src}\n```\n\n{_examples()}")
        (out / "Program.lean").write_text(llm_mod.extract_block(reply) + "\n")
        (out / ".forge").mkdir(exist_ok=True)
        (out / ".forge" / "generate-conversation.json").write_text(json.dumps(conv.messages, indent=1))
    (out / "PROMPT.md").write_text(f"# Prompt\n\n{prompt}\n")
    return manifest(out, target="lean-svm", template=template, name=name, prompt=prompt, generator=generator,
                    spec="Program.lean", program="Program.lean", sos_rev=env["SOS_REV"])


def generate(prompt: str, out: Path, target: str = "rust", template: str = "vault", name: str | None = None,
             with_proofs: bool = False, use_llm: bool = True, llm=None) -> dict:
    out = Path(out)
    name = name or re.sub(r"[^a-z0-9_]", "_", out.name.lower()).strip("_") or "forge_program"
    if llm is None and use_llm:
        llm = llm_mod.get_llm()
    if target == "lean-svm":
        return gen_lean_svm(out, name, prompt, template, llm)
    out.mkdir(parents=True, exist_ok=True)
    if template == "risk_vault":
        return gen_rust_risk_vault(out, name, prompt)
    return gen_rust_vault(out, name, prompt, with_proofs, llm)
