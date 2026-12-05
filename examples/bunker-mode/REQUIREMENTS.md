# bunker-mode: R1–R8, checked locally (free) against the Rust as submitted

Pinned source: `vendor/bunker-mode` @ `6eea97c6b7a870a4be844ef119578df413dc5f16`
(bunker-mode PR #1, branch `sync/solanafork-b4567333`, still open; `main` has no ARISTOTLE.md or bunker-vault yet).
The Rust is not edited. Every check below lives in this kit (`harness/`, `lean/`).

Build profile as pinned by bunker-mode: `opt-level = 3`, `overflow-checks = true`.
`cargo test --workspace --release` in bunker-mode: **38 passed, 0 failed**.
Our harness (`harness/`, proptest, real ML-DSA-65 / FN-DSA-512 / SLH-DSA-SHA2-128s keys): **12 passed**
(7 counterexample reproductions + 5 property tests, 64 cases each).
Lean model (`lean/`, core Lean v4.36.0, no Mathlib): `lake build` clean, **0 sorry**; lean-prover's verifier:
"formally verified under documented assumptions", axioms only propext / Classical.choice / Quot.sound.
4 of the 10 model holes were closed by lean-prover's automation (no LLM), the rest by hand; R1 and R8-valid by hand.

| Req | Status | Evidence |
|---|---|---|
| R1 3-of-3 quorum | **Proved locally on the model**; Rust-level: tested | `BunkerR1.lean` `r1_quorum` (iff: Nodup slots, all of 0/1/2 present, schemes match, every sig accepted; any order). proptest `r1_quorum_iff_one_valid_approval_per_slot` (permutations, duplicates, wrong scheme, slot ≥ 3, forged sig). |
| R2 rejection leaves state | **Proved locally on the model**; tested | `r2_rejection_unchanged`, `r2_nonce_kept` (+ helper `apply_outcome`). proptest `r2_rejection_changes_nothing` over all 8 rejection kinds. |
| R3 operator powers / frozen | **Refuted as written** (missing precondition); frozen half proved | `harness/tests/counterexamples.rs::r3_missing_balance_precondition`: Bunker state, balance 0, valid-quorum `Withdraw 1` → `InsufficientFunds`. Holds with `amount ≤ balance`. `r3_operator_withdraw_frozen`, `r3_operator_setop_frozen` proved. |
| R4 timelocks | **Refuted as written** (core); holds with representability precondition | `r4_core_finalize_panics_instead_of_err`: Engage; BeginDisengage at now=0 (unlock 100); `finalize(i64::MIN)` panics on `unlock_at - now` overflow instead of returning `TimelockActive`. Lean: `r4_counterexample` (panic), `r4_disengage_not_early`, `r4_recovery_not_early` (proved with `I64MIN ≤ unlock_at - now`). The on-chain `finalize` has no subtraction: holds by reading. |
| R5 recovery rotates epoch | **Proved locally on the model**; tested | `r5_recovery_installs`, `r5_recovery_succeeds`, `r5_old_epoch_rejected` (lean-prover automation: grind). proptest `r5_recovery_rotates_and_invalidates_old_epoch`. |
| R6 failed instruction changes nothing | **Refuted at the Rust level, by reading** (not executable on host) | (a) `submit_approved`: `check_and_consume_receipt` marks the receipt CONSUMED and writes its header before the action `match` can fail (Engage while Bunker → InvalidState; BeginDisengage in wrong state; invalid SetAttesters; RotateSlot ≥ 3; DestinationMismatch; InsufficientFunds). (b) `pay()` lowers vault lamports, then the destination `checked_add` can fail. Harmless on chain because the runtime reverts a failed instruction. Host execution impossible: `solana-get-sysvar` returns UNSUPPORTED_SYSVAR off-chain and LiteSVM rolls back failed instructions. |
| R7 on-chain attester checks | **Holds by reading**; needs Aristotle for a proof | `check_attesters`: all trailing accounts must be signers, members, distinct, n ≥ M; receipt checks run before any vault mutation. |
| R8 wire round-trip / binding | **Holds for valid inputs; refuted outside them** | Proved: `r8_putCompact_injective_on_valid`. Refuted: `r8_putCompact_not_injective` (Lean, `decide`) and harness `r8_intent_preimage_not_injective_on_attester_sets` (count=1, differing key[1], same preimage); `r8_roundtrip_fails_for_count_above_max` (count=6); `r8_roundtrip_changes_instruction_with_nonzero_unused_keys`; `r8_roundtrip_fails_for_chunk_over_u16` (65,536-byte WriteReceiptChunk, u16 length). proptest `r8_roundtrips`, `r8_preimages_bind_fields`. The program rejects invalid sets via `is_valid`. |

## Assumptions added (all stated in the Lean model / tests)
- PQC `verify` is the assumed contract (ARISTOTLE.md N1); modelled as a Bool per approval (`sigOk`).
- R3: `amount ≤ balance`. R4 core: `unlock_at - now` is representable in i64.
- R2/R5: `policy_epoch ≠ u64::MAX`, nonce below `u64::MAX` (as ARISTOTLE.md states).
- Model abstracts keys/policies as Nat; `execute` takes the quorum result as a parameter `q` (R1 is proved separately).

## Not reached
- `crates/bunker-bench` and `programs/pqc-verify-bench` are not reached by any R1–R8 path (they are benches;
  on-chain PQC verify exceeds CU / stack limits in SBF, which is why N1 exists). They are dropped from the Aristotle bundle.
- PQC crate bodies (`bunker-pqc`) are not verified; assumed contracts.
- Unreachable: nonce / epoch u64 overflow after `apply` leaves partial state (needs 2^64 calls from `Vault::new`).

## Aristotle (prepared, NOT submitted)
See `aristotle/ARISTOTLE-BUNDLE.md`. No credits spent.
