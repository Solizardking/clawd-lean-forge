# Aristotle bundles for bunker-mode (PREPARED, NOT SUBMITTED)

Nothing here has been uploaded. Each bundle needs dev's explicit OK on its cap, then the one-time confirmation in
aristotle-agent (CreditGate default 300, max 5000; since PR #5, our own prover runs first and Aristotle only gets the
lemmas it fails). Balance at time of writing, per dev: about 4,413 of 5,500 credits.

Contents of every bundle (20 files): `bunker-mode/` = ARISTOTLE.md, Cargo.toml, Cargo.lock, crates/bunker-core,
crates/bunker-wire, crates/bunker-pqc, programs/bunker-vault, all byte-identical to bunker-mode@6eea97c, except
Cargo.toml drops the two bench workspace members (and Cargo.lock loses their two entries), which R1–R8 do not reach;
`cargo check --workspace` passes on it. `lean-model/` = our proved core-Lean model. `PROMPT.txt` = the per-property prompt
from `prompts/`. sha256 per file is in each `*.plan.json`.

One property per submission, hard cap, cancel at cap (lesson from the harmonic-grant pilot).

| Bundle | Property | Proposed cap (credits) | Recommendation |
|---|---|---|---|
| bunker-R1 | R1 quorum on the Rust `verify_quorum` | 250 | Submit first: model already proved, Rust function is small. |
| bunker-R2_R5 | R2 (then R5) on `execute_signed` / `finalize` | 250 | Submit second. |
| bunker-R7 | R7 on-chain attester checks | 300 | Submit third; only reading evidence so far. |
| bunker-R6 | R6 | 150 | Skip: already refuted by reading; would only formalise the counterexample. |

Proposed total if dev approves R1 + R2_R5 + R7: **800 credits** (≤ 1,000), leaving ~3,600. With R6: 950.
Cost per credit (~$1) is an unconfirmed assumption from harmonic-grant notes.

To prepare against a running aristotle-agent (still no submit): `ARISTOTLE_AGENT_URL=... python -m clawd_forge.cli`
→ `clawd_forge.aristotle.prepare(bundle, name, cap)`; it calls upload → scan → prover-first → submit/prepare and drops the
confirmation token. The submit itself is dev's click in aristotle-agent.
