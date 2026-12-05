"""Prove: lean-prover (vendor/lean-prover) is the prover loop. Nothing here re-implements it.

Model choice, in order:
  1. OPENROUTER_API_KEY set -> `OpenRouterProver`, a lean_prover Model that calls OpenRouter with reasoning on
     (OPENROUTER_MODEL, default qwen/qwen4-35b-a3b) and keeps one conversation per theorem, so Lean's error
     feedback goes back with the previous turn's reasoning_details intact.
  2. LEAN_PROVER_BASE_URL / LEAN_PROVER_MODEL set (e.g. a DeepSeek-Prover-V2-7B vLLM/llama.cpp server, or the
     lean-prover Fly deployment) -> lean_prover's own OpenAI-compatible backend, `--prompt-style prover`.
  3. Otherwise automation only (lean-prover's tactic search: grind/omega/simp/decide ...).
Aristotle is never called from here: see aristotle.py (prepare-only, behind aristotle-agent's caps).
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from . import llm as llm_mod
from .paths import use_vendor_python


def _lp():
    if not use_vendor_python("lean-prover"):
        raise SystemExit("vendor/lean-prover missing: git submodule update --init vendor/lean-prover")
    import lean_prover  # noqa: F401
    from lean_prover import models, prove, verify
    return models, prove, verify


def openrouter_model(client=None, whole_attempts: int = 3, step_k: int = 3):
    models, _, _ = _lp()

    class OpenRouterProver(models.Model):
        style = "generic"

        def __init__(self, client):
            self.client = client
            self.name = f"openrouter:{client.model} (reasoning on)"
            self.whole_attempts, self.step_k = whole_attempts, step_k
            self.convs: dict[str, llm_mod.Conversation] = {}
            self.calls = 0

        def chat(self, prompt, temperature=None):
            self.calls += 1
            msg, _ = self.client.complete([{"role": "system", "content": models.SYSTEM},
                                           {"role": "user", "content": prompt}], temperature)
            return msg.get("content") or ""

        def whole_proof(self, header, decl, goal, feedback):
            k = hashlib.sha256(decl.encode()).hexdigest()
            conv = self.convs.get(k)
            if conv is None or not feedback:
                conv = self.convs[k] = self.client.conversation(models.SYSTEM)
                prompt = (f"File header:\n```lean\n{header[:3000]}\n```\n\nDeclaration (the hole is `sorry`):\n"
                          f"```lean\n{decl[:4000]}\n```\n\nGoal at the hole:\n```\n{goal[:3000]}\n```\n\n"
                          "Write the tactic proof that replaces this `sorry` (no leading `by`). Core Lean only.")
            else:  # same theorem, next attempt: send only Lean's new error; history keeps reasoning_details
                prompt = "Lean rejected that proof:\n" + feedback[-1][:1500] + "\nGive a corrected tactic block."
            self.calls += 1
            return conv.ask(prompt)

    return OpenRouterProver(client or llm_mod.OpenRouter())


def choose_model(client=None):
    models, _, _ = _lp()
    if client is not None or llm_mod.key_present():
        return openrouter_model(client)
    if os.environ.get("LEAN_PROVER_MODEL"):
        import argparse
        p = argparse.ArgumentParser()
        models.add_model_args(p)
        a = p.parse_args([])
        a.prompt_style = os.environ.get("LEAN_PROVER_PROMPT_STYLE", "prover")
        return models.model_from_args(a)
    return models.NoModel()


def prove_file(path: Path, out: Path | None = None, model=None, hole_seconds: float = 60, max_tactics: int = 120,
               log=print) -> dict:
    _, prove, _ = _lp()
    model = model if model is not None else choose_model()
    rep = prove.prove_file(Path(path), out=out, model=model, hole_seconds=hole_seconds, max_tactics=max_tactics, log=log)
    rep["model"] = getattr(model, "name", "none")
    return rep


def verify_path(path: Path, original: Path | None = None) -> dict:
    """lean-prover's verifier: lake build, holes, kernel axiom audit of every theorem, statement hashes."""
    _, _, verify = _lp()
    v = verify.verify(Path(path), original=original)
    return json.loads(v.to_json())
