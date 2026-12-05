//! Shared fixtures: real PQC test keys (bunker-pqc's `TestSigner`), a vault built through the public API.
use bunker_core::*;
use bunker_pqc::{signer::TestSigner, SLOT_SCHEMES};
use std::sync::OnceLock;

pub struct Keys(pub [TestSigner; 3]);

impl Keys {
    pub fn new() -> Self {
        Keys(SLOT_SCHEMES.map(TestSigner::generate))
    }
    pub fn signer_keys(&self) -> [SignerKey; 3] {
        [0, 1, 2].map(|i| SignerKey { scheme: self.0[i].scheme(), pk: self.0[i].public_key().to_vec() })
    }
    pub fn policy(&self) -> Policy {
        Policy::new(self.signer_keys()).unwrap()
    }
    pub fn approve(&self, intent: &Intent) -> Vec<Approval> {
        let m = intent.signing_bytes();
        (0..3).map(|i| Approval { slot: i as u8, scheme: self.0[i].scheme() as u8, sig: self.0[i].sign(&m) }).collect()
    }
}

impl Default for Keys {
    fn default() -> Self {
        Self::new()
    }
}

pub fn primary() -> &'static Keys {
    static K: OnceLock<Keys> = OnceLock::new();
    K.get_or_init(Keys::new)
}

pub fn recovery() -> &'static Keys {
    static K: OnceLock<Keys> = OnceLock::new();
    K.get_or_init(Keys::new)
}

pub const CHAIN: [u8; 32] = [7u8; 32];
pub const VAULT: [u8; 32] = [9u8; 32];
pub const OPERATOR: [u8; 32] = [3u8; 32];

pub fn vault(balance: u64) -> Vault {
    Vault::new(VaultConfig {
        chain_id: CHAIN,
        vault_id: VAULT,
        operator: OPERATOR,
        attesters: AttesterSet::new(1, &[[5u8; 32]]).unwrap(),
        primary: primary().policy(),
        recovery: recovery().policy(),
        disengage_delay: 100,
        recovery_delay: 200,
        max_intent_ttl: 1_000,
        initial_balance: balance,
    })
}

pub fn intent(v: &Vault, action: Action, now: i64) -> Intent {
    Intent { chain_id: v.chain_id(), vault: v.vault_id(), policy_epoch: v.policy_epoch(), nonce: v.next_nonce(),
             expires_at: now + 10, action }
}

/// Observable vault fields named in R2.
pub fn snapshot(v: &Vault) -> (u64, State, u64, [u8; 32], Policy, Policy, u64) {
    (v.next_nonce(), v.state().clone(), v.balance(), *v.operator(), v.primary().clone(), v.recovery().clone(),
     v.policy_epoch())
}
