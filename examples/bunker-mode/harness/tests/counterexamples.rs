//! Concrete counterexamples to requirements in vendor/bunker-mode/ARISTOTLE.md, as written.
//! Each test PASSES when the counterexample reproduces. No bunker-mode source is edited.
use bunker_core::*;
use bunker_forge_harness::*;
use bunker_wire::{Action as WAction, Approved, VaultInstruction};

/// R4 (core): "Vault::finalize returns Err" when now < unlock_at. With overflow-checks = true (the build pin),
/// `unlock_at - now` in the TimelockActive error panics when the difference overflows i64.
/// Sequence: Vault::new -> execute_signed(Engage) -> execute_signed(BeginDisengage, now=0) -> finalize(i64::MIN).
#[test]
fn r4_core_finalize_panics_instead_of_err() {
    let mut v = vault(1_000);
    let i = intent(&v, Action::Engage, 0);
    v.execute_signed(&i, &primary().approve(&i), 0).unwrap();
    let i = intent(&v, Action::BeginDisengage, 0);
    v.execute_signed(&i, &primary().approve(&i), 0).unwrap();
    assert!(matches!(v.state(), State::DisengagePending { unlock_at: 100 }));
    let r = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| v.finalize(i64::MIN)));
    assert!(r.is_err(), "expected an overflow panic, got {:?}", r);
}

/// R4 with the precondition the spec leaves implicit (now - unlock_at representable): Err, nothing changes.
#[test]
fn r4_core_holds_for_realistic_now() {
    let mut v = vault(1_000);
    let i = intent(&v, Action::Engage, 0);
    v.execute_signed(&i, &primary().approve(&i), 0).unwrap();
    let i = intent(&v, Action::BeginDisengage, 0);
    v.execute_signed(&i, &primary().approve(&i), 0).unwrap();
    let before = snapshot(&v);
    assert!(matches!(v.finalize(99), Err(BunkerError::TimelockActive { remaining: 1 })));
    assert_eq!(before, snapshot(&v));
}

/// R3 as written omits `amount <= balance`: in Bunker, execute_signed(Withdraw) with a valid quorum, matching
/// domain/nonce/expiry/epoch, and amount > balance returns Err(InsufficientFunds) instead of applying.
#[test]
fn r3_missing_balance_precondition() {
    let mut v = vault(0);
    let i = intent(&v, Action::Engage, 0);
    v.execute_signed(&i, &primary().approve(&i), 0).unwrap();
    let i = intent(&v, Action::Withdraw { to: [1; 32], amount: 1 }, 0);
    assert_eq!(v.execute_signed(&i, &primary().approve(&i), 0).unwrap_err(), BunkerError::InsufficientFunds);
}

fn set(threshold: u8, count: u8, keys: [[u8; 32]; 5]) -> bunker_wire::AttesterSet {
    bunker_wire::AttesterSet { threshold, count, keys }
}

/// R8: "intent_preimage changes if ... action changes". Two different SetAttesters actions (they differ only in
/// a key slot beyond `count`) give the same preimage: put_compact writes only the first `count` keys.
/// (The program rejects such a set with is_valid() before applying it, so this needs an invalid set.)
#[test]
fn r8_intent_preimage_not_injective_on_attester_sets() {
    let mut k1 = [[0u8; 32]; 5];
    k1[0] = [1; 32];
    let mut k2 = k1;
    k2[1] = [2; 32];
    let a1 = WAction::SetAttesters { set: set(1, 1, k1) };
    let a2 = WAction::SetAttesters { set: set(1, 1, k2) };
    assert_ne!(a1, a2);
    let p1 = bunker_wire::intent_preimage(&CHAIN, &VAULT, 0, 0, 10, &a1);
    let p2 = bunker_wire::intent_preimage(&CHAIN, &VAULT, 0, 0, 10, &a2);
    assert_eq!(p1, p2);
}

fn approved(action: WAction) -> VaultInstruction {
    VaultInstruction::SubmitApproved(Approved {
        key_version: 0, nonce: 0, expires_at: 10, intent_digest: [0; 32], policy_commitment: [0; 32],
        witness_commitment: [0; 32], action,
    })
}

/// R8: "VaultInstruction::unpack of pack output returns the same instruction". An AttesterSet with count = 6
/// packs (members() clamps to 5) but unpack rejects count > 5.
#[test]
fn r8_roundtrip_fails_for_count_above_max() {
    let ix = approved(WAction::SetAttesters { set: set(1, 6, [[1; 32], [2; 32], [3; 32], [4; 32], [5; 32]]) });
    assert!(VaultInstruction::unpack(&ix.pack()).is_err());
}

/// R8: same, with garbage beyond `count`: unpack succeeds but returns a different instruction (keys zeroed).
#[test]
fn r8_roundtrip_changes_instruction_with_nonzero_unused_keys() {
    let mut k = [[0u8; 32]; 5];
    k[0] = [1; 32];
    k[4] = [9; 32];
    let ix = approved(WAction::SetAttesters { set: set(1, 1, k) });
    let back = VaultInstruction::unpack(&ix.pack()).unwrap();
    assert_ne!(back, ix);
}

/// R8: WriteReceiptChunk's length is packed as u16. A 65,536-byte chunk does not round-trip.
/// (Unreachable on chain: a transaction is at most 1,232 bytes.)
#[test]
fn r8_roundtrip_fails_for_chunk_over_u16() {
    let ix = VaultInstruction::WriteReceiptChunk { offset: 0, data: vec![0u8; 65_536] };
    assert_ne!(VaultInstruction::unpack(&ix.pack()).ok(), Some(ix));
}
