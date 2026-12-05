# clawd-lean-forge

Prompt → Solana program + Lean 4 spec → proofs → exact verdicts. One kit, built from the Solizardking Lean repos
(pinned as submodules, not copied). Devnet / clawd chain only. $CLAWD.

```
prompt ─► generate ─► Rust (native) program + Lean spec        or   Lean program (lean-svm → sBPF)
             │          (OpenRouter qwen, reasoning on;               (sos new + LLM edit of Program.lean)
             │           mock path when no key)
             ▼
          prove  ─► lean-prover: automation (grind/omega/simp…) + LLM whole-proof + best-first search
             │       OpenRouter qwen with reasoning_details kept per theorem; or DeepSeek-Prover via LEAN_PROVER_MODEL;
             │       Aristotle only as an approval-gated fallback (prepare-only from here, never submits)
             ▼
          verify ─► lake build · no sorry/admit · kernel axiom audit · statement hashes (lean-prover verify)
                    cargo test · cargo build-sbf (size, sha256) · lsc native vector run
                    sos build / LiteSVM test / sos prove (refine_auto, opt-in) · solanaOS-lean semantics coverage + oracle
             ▼
          FORGE-REPORT.md + forge-report.json, one verdict per stage:
          PROVED · SORRY · FAILED · NOT_PROVEN · PASSED · SKIPPED   (tests are evidence, not proof)
```

## Quick start

```bash
git clone --recurse-submodules git@github.com:Solizardking/clawd-lean-forge.git && cd clawd-lean-forge
python3 -m venv venv && . venv/bin/activate && pip install -e vendor/lean-prover
python3 -m clawd_forge.cli doctor                      # what is installed / pinned; key presence only
export OPENROUTER_API_KEY=...                           # optional; never printed or stored
export OPENROUTER_MODEL=qwen/qwen4-35b-a3b              # default
python3 -m clawd_forge.cli demo runs/vault              # Rust vault, spec without proofs → prover fills holes
python3 -m clawd_forge.cli demo runs/svm --target lean-svm   # Lean program compiled to sBPF via lean-svm
python3 -m clawd_forge.cli run runs/svm --bytecode      # + sos prove (refine_auto); needs a big machine
python3 -m clawd_forge.cli serve                        # local API on 127.0.0.1:8787 for the web page
cd web && npm install && npm run dev                    # http://127.0.0.1:5173
python3 -m unittest discover -s tests                   # 23 tests, no network
```

Requirements: elan (Lean v4.36.0), Rust + `cargo build-sbf` (Agave), Node 20+. lsc and the solanaOS-lean oracle are
built from their submodules (`lake build` inside each).

## Demo results (this box, 2026-12-04/05, no OpenRouter key, so the mock generator)

| Run | Overall | Stages |
|---|---|---|
| `runs/vault` (Rust, spec with proofs stripped) | **SORRY** | lean_spec SORRY: 19 theorems audited; lean-prover automation closed 7 of 8 stripped proofs, `deposit_then_withdraw` left open · cargo_test PASSED (3) · sbf_build PASSED (18,896 B) · lsc_native PASSED (9/9 vectors) · semantics 901/2027 insns (44.4%) inside solanaOS-lean's model · 51 s |
| `runs/vault_ref` (`--with-proofs`) | **SPEC PROVED; program tested, not proven to refine the spec** | lean_spec PROVED (17 theorems, 0 holes, axioms only propext/Classical.choice/Quot.sound) |
| `runs/svm_vault` (lean-svm) | **SPEC PROVED; program tested, not proven to refine the spec** | sos_build PASSED (5,272 B) · lean_spec PROVED (9 theorems) · LiteSVM PASSED (22 checks) · bytecode SKIPPED · semantics 235/586 (40.1%) |
| `demo_vault` `sos prove --json` (13 min) | bytecode **NOT_PROVEN** | source 9 theorems ok; refine_auto: "CPI is not handled automatically" |

## Flagship: bunker-mode R1–R8

See [`examples/bunker-mode/REQUIREMENTS.md`](examples/bunker-mode/REQUIREMENTS.md). Lean model (core Lean, 0 sorry, kernel-checked):
R1, R2, R5 proved on the model; R3 and R4 refuted as written (counterexamples reproduce in `harness/`), and proved with
the missing precondition; R6 refuted by reading (not executable on host); R7 holds by reading; R8 proved for valid sets,
refuted outside them. Harness: 12 tests pass. bunker-mode's own suite: 38 pass. Aristotle bundles are prepared, not
submitted: [`examples/bunker-mode/aristotle/ARISTOTLE-BUNDLE.md`](examples/bunker-mode/aristotle/ARISTOTLE-BUNDLE.md) (proposed 800 credits over 3 runs, needs dev's OK).

## What each pinned repo gives the kit

| Repo (pin) | Feature | Used? | How |
|---|---|---|---|
| lean-prover `0ef3d43` | `verify` (build, holes, axiom audit, statement hashes) | yes | `clawd_forge.prove.verify_path` → `lean_prover.verify` |
| | `prove` (automation + LLM + best-first) | yes | `prove_file`; forge plugs OpenRouter in as a `lean_prover.models.Model` subclass that keeps `reasoning_details` (lean-prover's own OpenAICompat does not send reasoning) |
| | DeepSeek-Prover / OpenAI-compatible backends, REPL | yes | `LEAN_PROVER_MODEL` / its CLI args; REPL v4.36.0 |
| lean-solana-client `b644f1f` | `sos new/build/test/prove/hash-check` (lean-svm kit) | yes | lean-svm target; pinned with `SOS_GIT`/`SOS_REV` |
| | `spec-gen.mjs` ELF → Lean `Prog` decoder | yes | semantics coverage stage |
| | `lsc` (Lean → x86-64 static ELF) | yes | `lsc_native` stage runs the shared vectors natively |
| solana-os-lean-programs `5bbee1e` | Lean programs (Airdrop, PToken) + sBPF build scripts | yes | Airdrop.lean is the LLM few-shot; build path is the reference for the lean-svm target |
| solanaOS-lean `6e18963` (PR #13 already merged) | sBPF executable semantics (ALU64, mov, lddw, exit) | yes | coverage: fraction of a program's instructions inside the model |
| | differential oracle (sbpf-oracle vs solana-sbpf 0.13.1) | yes, opt-in | `--oracle`; writes to /tmp, never into the submodule |
| | packages/kit TS plugins | no | web uses the forge API instead; candidate for later |
| aristotle-agent `ca49608` (includes PR #5 prover-first and PR #6 Dynamic auth, both merged) | codegen `write_template` (risk_vault) | yes | `--template risk_vault` |
| | upload → scan → **prover-first** → submit/prepare, CreditGate (≤5000), one-time confirm | yes, prepare-only | `clawd_forge.aristotle.prepare` stops before `/api/runs/submit`, drops the token; stops entirely if our prover closed everything |
| | Dynamic login pattern (frontend) | yes | web/ follows it (email OTP, external wallets, WaaS on `userChanged`) |
| clef-programs `fd05f74` | `POST /api/lean-report` consumes `sos prove --json` | yes, opt-in | `clawd_forge.clef` writes the payload; posting needs admin token; devnet/clawd only |
| leanclient `c9ef069` | dashboard | no | not needed at runtime |
| bunker-mode `6eea97c` (PR #1 head, open; main lacks ARISTOTLE.md) | ARISTOTLE.md R1–R8, vault + program | yes | flagship example: harness, Lean model, Aristotle bundles |
| harmonic-grant `d25bbfd` | grant budget policy, pilot lessons | yes | one property per submission, hard cap; zk-clawd-primitives listed as "later" |

## Compared with lean-solana-kit (MidTermDev, v0.1.1 @ cc976ca, read in full)

| | lean-solana-kit | clawd-lean-forge |
|---|---|---|
| Lean → sBPF build, LiteSVM tests, `refine_auto` | yes (`lsk`) | yes, through `sos` (port of lsk v0.1.0) |
| refine_auto coverage | larger: Spec/Alu32, Far, KeyEq, Layout, SkipCall, ZeroWords not in our sos port | smaller; CPI programs end NOT_PROVEN |
| Program on mainnet | Lean AMM (per their README) | none: devnet / clawd chain only by design |
| Generate from a prompt (LLM, reasoning kept across turns) | no | yes (OpenRouter qwen; mock without key) |
| Fill source-level proof holes automatically | no (`proof-gen.mjs` states the bytecode refinement theorem and leaves its proof to `refine_auto`; source theorems are hand-written) | yes: lean-prover automation + LLM + search |
| Kernel axiom audit | yes (`lsk prove` prints axioms, rejects extras) | yes (lean-prover verify), plus statement hashes so a proof cannot weaken its theorem |
| Rust (native) target with shared spec vectors | no | yes (cargo test, build-sbf, lsc native run) |
| Executable-semantics coverage / differential oracle | no | yes (solanaOS-lean) |
| Requirement-level verification of an existing Rust program | no | yes (bunker-mode: harness + Lean model + refutations) |
| Aristotle fallback | no | prepare-only, prover-first, capped, never submits |
| Web page with wallet login | no | yes (Dynamic: EVM/Solana/Bitcoin, email OTP; receipts signed in the user's wallet) |

Fair summary: lsk proves more about bytecode today; this kit covers more of the path from prompt to report and is one
of the first to put generation, hole-filling, requirement checks and wallet-signed receipts in one place.

## Prove / skip / later

| Program | Call | Why / properties |
|---|---|---|
| bunker-mode | **prove** | flagship; R1/R2/R5 on Rust via Aristotle after OK; model already proved locally |
| solana-os-lean-programs Airdrop, PToken | later | refine_auto needs more RAM than this box (a 13-min run already loaded it); properties: no double claim, mint authority only |
| sos vault template | spec proved; bytecode later | CPI not handled by refine_auto |
| aristotle-agent risk_vault | Aristotle path | Rust-only; withdraw cap, timelock, authority |
| harmonic-grant zk-clawd-primitives | later | fix the floating-VK issue first; then verifier soundness wrapper |
| solanaOS-lean PoCs | done | already zero-sorry upstream |
| clef-programs | skip | TS Worker; maybe its merkle code later |
| leanclient | skip | dashboard |

## Safety rules built in
No mainnet (memo receipts use the devnet RPC and refuse a mainnet wallet network) · the server binds 127.0.0.1, holds no
keys and signs nothing · keys only from env, never logged · Aristotle never submitted from here · keypairs, `.env`,
`house.json` git-ignored · Aristotle bundler refuses files that look like secrets.
