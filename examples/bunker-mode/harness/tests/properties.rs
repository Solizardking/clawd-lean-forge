//! Property tests for R1, R2, R5, R8 (the parts that hold). Real ML-DSA-65 / FN-DSA-512 / SLH-DSA keys.
use bunker_core::*;
use bunker_forge_harness::*;
use bunker_wire::{Action as WAction, AttesterSet, KeyRef, VaultAccount, VaultInstruction};
use proptest::prelude::*;

fn cfg() -> ProptestConfig {
    ProptestConfig { cases: 64, ..ProptestConfig::default() }
}

proptest! {
    #![proptest_config(cfg())]

    /// R1: any permutation of the three valid approvals is accepted; any multiset that is not exactly one per
    /// slot with the right scheme is rejected (signatures fixed and valid, so only structure varies).
    #[test]
    fn r1_quorum_iff_one_valid_approval_per_slot(order in Just([0usize,1,2]).prop_shuffle(),
                                                   picks in proptest::collection::vec(0usize..3, 0..5),
                                                   bad_scheme in 0u8..6, bad_slot in 3u8..=255) {
        let v = vault(10);
        let i = intent(&v, Action::Engage, 0);
        let msg = i.signing_bytes();
        let ap = primary().approve(&i);
        let p = v.primary();
        let perm: Vec<Approval> = order.iter().map(|&k| ap[k].clone()).collect();
        prop_assert!(verify_quorum(p, &msg, &perm).is_ok());
        let multi: Vec<Approval> = picks.iter().map(|&k| ap[k].clone()).collect();
        let exactly_once = picks.len() == 3 && { let mut s = picks.clone(); s.sort(); s == vec![0,1,2] };
        prop_assert_eq!(verify_quorum(p, &msg, &multi).is_ok(), exactly_once);
        let mut wrong = perm.clone();
        if bad_scheme != wrong[0].scheme { wrong[0].scheme = bad_scheme; prop_assert!(verify_quorum(p, &msg, &wrong).is_err()); }
        let mut unk = perm.clone(); unk[1].slot = bad_slot;
        prop_assert!(verify_quorum(p, &msg, &unk).is_err());
        let mut forged = perm.clone(); forged[2].sig[0] ^= 1;
        prop_assert!(verify_quorum(p, &msg, &forged).is_err());
    }

    /// R2: each listed rejection leaves every observable field unchanged, and the same nonce still succeeds.
    #[test]
    fn r2_rejection_changes_nothing(which in 0usize..8, delta in 1u64..1000) {
        let mut v = vault(1_000);
        let now = 50;
        let good = intent(&v, Action::Engage, now);
        let mut bad = good.clone();
        let mut ap = primary().approve(&good);
        match which {
            0 => bad.chain_id = [0; 32],                       // WrongDomain
            1 => bad.expires_at = now - 1,                     // Expired
            2 => bad.expires_at = now + 1_000 + delta as i64,  // ExpiryTooFar
            3 => bad.policy_epoch = delta,                     // StaleEpoch
            4 => bad.nonce = delta,                            // BadNonce
            5 => { ap.pop(); }                                 // MissingSigner
            6 => { ap[1] = ap[0].clone(); }                    // DuplicateSigner
            _ => { ap[0].sig[3] ^= 1; }                        // InvalidSignature
        }
        let before = snapshot(&v);
        prop_assert!(v.execute_signed(&bad, &ap, now).is_err());
        prop_assert_eq!(&before, &snapshot(&v));
        let ok = primary().approve(&good);
        prop_assert!(v.execute_signed(&good, &ok, now).is_ok());
        prop_assert_eq!(v.next_nonce(), before.0 + 1);
    }

    /// R8 (valid inputs): pack/unpack round-trips for VaultAccount and for SubmitApproved with valid sets;
    /// a truncated or extended buffer is rejected.
    #[test]
    fn r8_roundtrips(kv in any::<u64>(), nonce in any::<u64>(), exp in any::<i64>(), b in any::<[u8;32]>(),
                     m in 1u8..=5, extra in 0u8..5, cut in 1usize..40) {
        let n = (m + extra).min(5);
        let members: Vec<[u8;32]> = (0..n).map(|i| { let mut k = b; k[0] = i + 1; k[31] |= 1; k }).collect();
        let set = AttesterSet::new(m, &members).unwrap();
        for action in [WAction::SetAttesters { set }, WAction::Withdraw { to: b, amount: kv },
                       WAction::RotateSlot { slot: 1, key: KeyRef { scheme: 2, key_hash: b } }, WAction::Engage] {
            let ix = VaultInstruction::SubmitApproved(bunker_wire::Approved { key_version: kv, nonce, expires_at: exp,
                intent_digest: b, policy_commitment: b, witness_commitment: b, action });
            let bytes = ix.pack();
            prop_assert_eq!(VaultInstruction::unpack(&bytes).unwrap(), ix);
            prop_assert!(VaultInstruction::unpack(&bytes[..bytes.len().saturating_sub(cut.min(bytes.len()-1))]).is_err());
            let mut longer = bytes.clone(); longer.push(0);
            prop_assert!(VaultInstruction::unpack(&longer).is_err());
        }
        let acct = VaultAccount { key_version: kv, next_nonce: nonce, engaged_at: exp, attesters: set, chain_id: b,
                                  ..Default::default() };
        let packed = acct.pack();
        prop_assert_eq!(VaultAccount::unpack(&packed).unwrap(), acct);
        prop_assert!(VaultAccount::unpack(&packed[..packed.len()-1]).is_err());
    }

    /// R8: each single-field change of intent_preimage / policy_preimage / key_hash_preimage changes the bytes.
    #[test]
    fn r8_preimages_bind_fields(kv in any::<u64>(), nonce in any::<u64>(), exp in any::<i64>(), amt in any::<u64>(),
                                b in any::<[u8;32]>(), d in 1u64..u64::MAX, pk in proptest::collection::vec(any::<u8>(), 1..64)) {
        let a = WAction::Withdraw { to: b, amount: amt };
        let base = bunker_wire::intent_preimage(&CHAIN, &VAULT, kv, nonce, exp, &a);
        let mut c2 = CHAIN; c2[0] ^= 1;
        let mut v2 = VAULT; v2[5] ^= 1;
        prop_assert_ne!(&base, &bunker_wire::intent_preimage(&c2, &VAULT, kv, nonce, exp, &a));
        prop_assert_ne!(&base, &bunker_wire::intent_preimage(&CHAIN, &v2, kv, nonce, exp, &a));
        prop_assert_ne!(&base, &bunker_wire::intent_preimage(&CHAIN, &VAULT, kv.wrapping_add(d), nonce, exp, &a));
        prop_assert_ne!(&base, &bunker_wire::intent_preimage(&CHAIN, &VAULT, kv, nonce.wrapping_add(d), exp, &a));
        prop_assert_ne!(&base, &bunker_wire::intent_preimage(&CHAIN, &VAULT, kv, nonce, exp.wrapping_add(d as i64 | 1), &a));
        prop_assert_ne!(&base, &bunker_wire::intent_preimage(&CHAIN, &VAULT, kv, nonce, exp,
            &WAction::Withdraw { to: b, amount: amt.wrapping_add(d) }));
        let keys = [KeyRef { scheme: 1, key_hash: b }, KeyRef { scheme: 2, key_hash: b }, KeyRef { scheme: 3, key_hash: b }];
        let pp = bunker_wire::policy_preimage(kv, &keys);
        prop_assert_ne!(&pp, &bunker_wire::policy_preimage(kv.wrapping_add(d), &keys));
        for i in 0..3 { let mut k2 = keys; k2[i].key_hash[0] ^= 1; prop_assert_ne!(&pp, &bunker_wire::policy_preimage(kv, &k2)); }
        let kh = bunker_wire::key_hash_preimage(1, &pk);
        prop_assert_ne!(&kh, &bunker_wire::key_hash_preimage(2, &pk));
        let mut pk2 = pk.clone(); pk2[0] ^= 1;
        prop_assert_ne!(&kh, &bunker_wire::key_hash_preimage(1, &pk2));
    }
}

/// R5: recovery installs the new primary, stays bunkered, bumps the epoch; an intent at the old epoch with
/// approvals valid under the old primary is rejected and changes nothing.
#[test]
fn r5_recovery_rotates_and_invalidates_old_epoch() {
    let mut v = vault(1_000);
    let fresh = Keys::new();
    let i = intent(&v, Action::BeginRecovery { new_primary: fresh.signer_keys() }, 0);
    v.execute_signed(&i, &recovery().approve(&i), 0).unwrap();
    let old_epoch = v.policy_epoch();
    let stale = intent(&v, Action::Withdraw { to: [1; 32], amount: 1 }, 200); // made before finalize
    let stale_ap = primary().approve(&stale);
    assert!(v.finalize(199).is_err());
    v.finalize(200).unwrap();
    assert_eq!(v.primary(), &fresh.policy());
    assert_eq!(*v.state(), State::Bunker);
    assert_eq!(v.policy_epoch(), old_epoch + 1);
    let before = snapshot(&v);
    assert_eq!(v.execute_signed(&stale, &stale_ap, 200).unwrap_err(), BunkerError::StaleEpoch);
    assert_eq!(before, snapshot(&v));
    let mut retarget = stale.clone();
    retarget.policy_epoch = v.policy_epoch();
    assert!(v.execute_signed(&retarget, &primary().approve(&retarget), 200).is_err(), "old primary must not sign at the new epoch");
}
