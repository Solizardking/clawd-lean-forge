set_option linter.unusedSimpArgs false

theorem deposit_adds (s s' : State) (amt : Nat) (h : deposit s amt = .ok s') :
    s'.balance = s.balance + amt := by
  unfold deposit at h
  repeat' split at h
  all_goals first
    | contradiction
    | (injection h with h; subst h; simp_all [Inv]; try omega)

theorem deposit_preserves_inv (s s' : State) (amt : Nat) (h : deposit s amt = .ok s') :
    Inv s' := by
  unfold deposit at h
  repeat' split at h
  all_goals first
    | contradiction
    | (injection h with h; subst h; simp_all [Inv]; try omega)

theorem deposit_keeps_authority (s s' : State) (amt : Nat) (h : deposit s amt = .ok s') :
    s'.authority = s.authority := by
  unfold deposit at h
  repeat' split at h
  all_goals first
    | contradiction
    | (injection h with h; subst h; simp_all [Inv]; try omega)

theorem withdraw_requires_authority (s s' : State) (signer amt : Nat)
    (h : withdraw s signer amt = .ok s') : signer = s.authority := by
  unfold withdraw at h
  repeat' split at h
  all_goals first
    | contradiction
    | (injection h with h; subst h; simp_all [Inv]; try omega)

theorem withdraw_subtracts (s s' : State) (signer amt : Nat)
    (h : withdraw s signer amt = .ok s') : s'.balance + amt = s.balance := by
  unfold withdraw at h
  repeat' split at h
  all_goals first
    | contradiction
    | (injection h with h; subst h; simp_all [Inv]; try omega)

theorem withdraw_preserves_inv (s s' : State) (signer amt : Nat) (hi : Inv s)
    (h : withdraw s signer amt = .ok s') : Inv s' := by
  unfold withdraw at h
  repeat' split at h
  all_goals first
    | contradiction
    | (injection h with h; subst h; simp_all [Inv]; try omega)

theorem withdraw_keeps_authority (s s' : State) (signer amt : Nat)
    (h : withdraw s signer amt = .ok s') : s'.authority = s.authority := by
  unfold withdraw at h
  repeat' split at h
  all_goals first
    | contradiction
    | (injection h with h; subst h; simp_all [Inv]; try omega)

theorem deposit_then_withdraw (s s1 : State) (amt : Nat) (h : deposit s amt = .ok s1) :
    withdraw s1 s.authority amt = .ok s := by
  unfold deposit at h
  repeat' split at h
  all_goals first
    | contradiction
    | (injection h with h; subst h; unfold withdraw; simp_all; try omega)
