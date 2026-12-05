# Vault demo: real model (qwen/qwen4-35b-a3b via OpenRouter, reasoning on) vs the mock run

Run on 2026-12-05 (box time, ET). Key present in env (never printed or stored). `reasoning_details` is stored on each
assistant turn and sent back on the next one (see `vault_qwen/generate-conversation.json`; unit test
`test_ask_json_retries_in_same_conversation_keeping_reasoning`).

| stage | mock run (`vault_mock/`) | real model (`vault_qwen/`) |
|---|---|---|
| generate | template as is | model rewrote `logic.rs` and the theorem statements (proofs stripped to `sorry`) |
| lean_spec | SORRY: 19 theorems, 7/8 holes closed by automation, `deposit_then_withdraw` open | SORRY: 19 theorems, 7/8 closed by automation, `deposit_then_withdraw` open |
| prove-holes with the model, 420 s budget | n/a (no model) | still open: 5 whole-proof / search attempts, 120 tactic calls, 359 s, 0 closed (`prove-holes.log`) |
| cargo_test | PASSED (3) | **FAILED**: 4 pass, 1 fail. The model's own test `withdraw_checks_order_matters` expects balance 1 after withdrawing 5 from 5 (it is 0). The program logic and the shared vectors are right; the test is wrong. Not edited. |
| sbf_build | PASSED, 18,896 B | PASSED, 18,896 B (same sha256, so the sBPF is identical) |
| lsc_native | PASSED 9/9 | PASSED 9/9 |
| semantics | 901/2027 (44.4%) | 901/2027 (44.4%) |
| overall | SORRY | FAILED (the model-written Rust test) |

So the real model did not beat the mock path on proofs: the same single hole stays open, and it added one wrong Rust test.
`Spec.after-prover.lean` is the final spec (7 proofs found by automation, 1 `sorry`).

## Problems found and fixed on the way (all in this branch)
- With max_tokens 8192 the model spent the whole budget on reasoning and returned an empty reply (8191 reasoning tokens).
  Default is now 32,768 and `llm.ask_json` re-asks in the same conversation when no JSON comes back.
- The model wrote helper lemmas and term-mode proofs, and some were wrong. `strip_proofs` now strips `lemma` and term
  proofs too, so the prover is the one that fills every proof.

## Tokens and cost (OpenRouter-reported `usage.cost`)
| call group | calls | prompt tok | completion tok (reasoning) | cost |
|---|---|---|---|---|
| demo with the 32k budget, first run that built | 1 | 2,657 | 19,377 (17,275) | $0.0071 |
| final demo (generate + prover) | 2 | 3,101 | 11,834 (10,151) | $0.0044 |
| prove-holes rerun, 420 s | 7 | 45,488 | 74,749 (74,525) | $0.0291 |
| **counted total** | 10 | 51,246 | 105,960 (101,951) | **$0.0406** |
Earlier calls from before the tally existed (one smoke call, one 8k empty reply, one crashed generate) are not counted;
roughly $0.006 more by the same rate, so about $0.047 in all.
