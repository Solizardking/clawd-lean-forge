//! Pure state transitions. This is the code the Lean spec (`../spec/Spec.lean`) models: same branches,
//! same order of checks, same error codes. `VECTORS` is the shared table also checked in Lean (`#guard`).

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct State {
    pub authority: [u8; 32],
    pub balance: u64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
#[repr(u32)]
pub enum VaultError {
    Unauthorized = 1,
    Overflow = 2,
    Insufficient = 3,
    ZeroAmount = 4,
}

/// Anyone may deposit a non-zero amount, as long as the balance stays within u64.
pub fn deposit(s: State, amt: u64) -> Result<State, VaultError> {
    if amt == 0 {
        return Err(VaultError::ZeroAmount);
    }
    let balance = s.balance.checked_add(amt).ok_or(VaultError::Overflow)?;
    Ok(State { balance, ..s })
}

/// Only the authority may withdraw, a non-zero amount, no more than the balance.
pub fn withdraw(s: State, signer: &[u8; 32], amt: u64) -> Result<State, VaultError> {
    if signer != &s.authority {
        return Err(VaultError::Unauthorized);
    }
    if amt == 0 {
        return Err(VaultError::ZeroAmount);
    }
    if amt > s.balance {
        return Err(VaultError::Insufficient);
    }
    Ok(State { balance: s.balance - amt, ..s })
}

/// (op, authority, balance, signer, amount, (tag, value)); op 0 deposit, 1 withdraw;
/// tag 0 = ok with new balance, 1 = error code. Keys are small numbers written into byte 0.
pub const VECTORS: &[(u8, u8, u64, u8, u64, (u8, u64))] = &[
    (0, 7, 0, 9, 100, (0, 100)),
    (0, 7, 100, 9, 0, (1, 4)),
    (0, 7, 18446744073709551615, 7, 1, (1, 2)),
    (0, 7, 18446744073709551610, 7, 5, (0, 18446744073709551615)),
    (1, 7, 100, 7, 40, (0, 60)),
    (1, 7, 100, 8, 40, (1, 1)),
    (1, 7, 100, 7, 101, (1, 3)),
    (1, 7, 100, 7, 0, (1, 4)),
    (1, 7, 100, 7, 100, (0, 0)),
];

pub fn key(n: u8) -> [u8; 32] {
    let mut k = [0u8; 32];
    k[0] = n;
    k
}

pub fn run(op: u8, auth: u8, bal: u64, signer: u8, amt: u64) -> (u8, u64) {
    let s = State { authority: key(auth), balance: bal };
    let r = if op == 0 { deposit(s, amt) } else { withdraw(s, &key(signer), amt) };
    match r {
        Ok(s2) => (0, s2.balance),
        Err(e) => (1, e as u32 as u64),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn shared_vectors_match_the_lean_spec() {
        for &(op, a, b, k, m, want) in VECTORS {
            assert_eq!(run(op, a, b, k, m), want, "vector {:?}", (op, a, b, k, m));
        }
    }

    #[test]
    fn deposit_then_withdraw_round_trips() {
        let s = State { authority: key(1), balance: 10 };
        let s1 = deposit(s, 5).unwrap();
        assert_eq!(withdraw(s1, &key(1), 5).unwrap(), s);
    }

    #[test]
    fn authority_never_changes() {
        let s = State { authority: key(3), balance: 50 };
        assert_eq!(deposit(s, 1).unwrap().authority, s.authority);
        assert_eq!(withdraw(s, &key(3), 1).unwrap().authority, s.authority);
    }

    #[test]
    fn deposit_rejects_zero_and_overflow() {
        let s = State { authority: key(1), balance: 10 };
        assert_eq!(deposit(s, 0), Err(VaultError::ZeroAmount));
        let big = State { authority: key(1), balance: u64::MAX - 1 };
        assert_eq!(deposit(big, 2), Err(VaultError::Overflow));
        assert_eq!(deposit(big, 1), Ok(State { authority: key(1), balance: u64::MAX }));
    }

    #[test]
    fn withdraw_checks_order_matters() {
        let s = State { authority: key(7), balance: 5 };
        // Wrong signer first, even for zero or excessive amounts.
        assert_eq!(withdraw(s, &key(8), 0), Err(VaultError::Unauthorized));
        assert_eq!(withdraw(s, &key(8), 99), Err(VaultError::Unauthorized));
        // Right signer: zero, then insufficient.
        assert_eq!(withdraw(s, &key(7), 0), Err(VaultError::ZeroAmount));
        assert_eq!(withdraw(s, &key(7), 6), Err(VaultError::Insufficient));
        assert_eq!(withdraw(s, &key(7), 6 - 1), Ok(State { authority: key(7), balance: 1 }));
    }
}
