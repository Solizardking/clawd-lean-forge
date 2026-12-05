/-!
# bunker-mode: a Lean 4 model of the requirements in ARISTOTLE.md

Model of `bunker-core`'s `Vault` (`execute_signed`, `finalize`, `operator_action`) and of `bunker-wire`'s
attester-set encoding, at the pinned commit of vendor/bunker-mode (PR #1 head 6eea97c). Core Lean only.

Modelling choices (each one is an assumption a reader must accept; listed again in ../REQUIREMENTS.md):
* Rust `&mut self` methods are modelled as `Vault → Outcome × Vault`: an error keeps whatever was already
  written, exactly as the Rust does, so "nothing changes on error" is a theorem here, not a modelling choice.
* `overflow-checks = true` (the build pin): an overflowing `i64` subtraction is `Outcome.panic`.
* Policies and keys are opaque identities (`Nat`); the PQC verifiers are an assumed contract: the quorum
  check is a parameter `q : Nat → Intent → Bool` ("verify_quorum accepts under policy p").
* Integers are unbounded (`Nat`/`Int`) with the u64/i64 bounds checked explicitly where the Rust checks them.
* This is a model, hand-transcribed; it is not extracted from the Rust. Aristotle (on the Rust) is what
  closes that gap; see ../ARISTOTLE-BUNDLE.md.
-/
namespace Bunker

def U64MAX : Nat := 18446744073709551615
def I64MIN : Int := -9223372036854775808
def I64MAX : Int := 9223372036854775807

inductive St where
  | normal
  | bunker
  | disPending (unlock : Int)
  | recPending (unlock : Int) (newPrimary : Nat)
  deriving DecidableEq, Repr

structure Vault where
  chain : Nat
  vaultId : Nat
  operator : Nat
  primary : Nat
  recovery : Nat
  balance : Nat
  state : St
  epoch : Nat
  nonce : Nat
  disDelay : Int
  recDelay : Int
  ttl : Int
  deriving DecidableEq, Repr

inductive Action where
  | withdraw (to amt : Nat)
  | setOperator (o : Nat)
  | engage
  | beginDisengage
  | cancelDisengage
  | beginRecovery (np : Nat)
  | cancelRecovery
  deriving DecidableEq, Repr

structure Intent where
  chain : Nat
  vaultId : Nat
  epoch : Nat
  nonce : Nat
  expires : Int
  action : Action
  deriving DecidableEq, Repr

inductive Err where
  | wrongDomain | expired | expiryTooFar | staleEpoch | badNonce | quorum
  | frozen | invalidState | notOperator | insufficient | timelock | nothingToFinalize | overflow
  deriving DecidableEq, Repr

inductive Outcome where
  | ok
  | err (e : Err)
  | panic
  deriving DecidableEq, Repr

def frozen (s : St) : Bool := s != .normal

/-- `i64::saturating_sub`. -/
def satSub (a b : Int) : Int := max I64MIN (min I64MAX (a - b))

/-- `check_precondition`. -/
def pre (v : Vault) : Action → Option Err
  | .withdraw _ amt => if amt > v.balance then some .insufficient else none
  | .setOperator _ => none
  | .engage => match v.state with | .normal | .disPending _ => none | _ => some .invalidState
  | .beginDisengage => match v.state with | .bunker => none | _ => some .invalidState
  | .cancelDisengage => match v.state with | .disPending _ => none | _ => some .invalidState
  | .beginRecovery _ => match v.state with | .recPending _ _ => some .invalidState | _ => none
  | .cancelRecovery => match v.state with | .recPending _ _ => none | _ => some .invalidState

def policyFor (v : Vault) : Action → Nat
  | .beginRecovery _ => v.recovery
  | _ => v.primary

/-- `apply` (after the quorum passed). Delays are checked additions in Rust; modelled with an explicit bound. -/
def apply (v : Vault) (a : Action) (now : Int) : Outcome × Vault :=
  match a with
  | .withdraw _ amt => if amt ≤ v.balance then (.ok, { v with balance := v.balance - amt }) else (.err .insufficient, v)
  | .setOperator o => (.ok, { v with operator := o })
  | .engage | .cancelDisengage | .cancelRecovery => (.ok, { v with state := .bunker })
  | .beginDisengage => if now + v.disDelay ≤ I64MAX then (.ok, { v with state := .disPending (now + v.disDelay) })
                       else (.err .overflow, v)
  | .beginRecovery np => if now + v.recDelay ≤ I64MAX then (.ok, { v with state := .recPending (now + v.recDelay) np })
                         else (.err .overflow, v)

/-- `Vault::execute_signed`. -/
def execute (q : Nat → Intent → Bool) (v : Vault) (i : Intent) (now : Int) : Outcome × Vault :=
  if i.chain ≠ v.chain ∨ i.vaultId ≠ v.vaultId then (.err .wrongDomain, v)
  else if now > i.expires then (.err .expired, v)
  else if satSub i.expires now > v.ttl then (.err .expiryTooFar, v)
  else if i.epoch ≠ v.epoch then (.err .staleEpoch, v)
  else if i.nonce ≠ v.nonce then (.err .badNonce, v)
  else match pre v i.action with
    | some e => (.err e, v)
    | none =>
      if q (policyFor v i.action) i = false then (.err .quorum, v)
      else
        match apply v i.action now with
        | (.ok, v1) => if v1.nonce + 1 > U64MAX then (.err .overflow, v1) else (.ok, { v1 with nonce := v1.nonce + 1 })
        | (r, v1) => (r, v1)

inductive OpAction where
  | withdraw (to amt : Nat)
  | setOperator (o : Nat)
  | engage
  | cancelDisengage
  deriving DecidableEq, Repr

/-- `Vault::operator_action`. -/
def operatorAction (v : Vault) (caller : Nat) (a : OpAction) : Outcome × Vault :=
  if caller ≠ v.operator then (.err .notOperator, v)
  else match a with
    | .withdraw _ amt =>
      if frozen v.state then (.err .frozen, v)
      else if amt ≤ v.balance then (.ok, { v with balance := v.balance - amt }) else (.err .insufficient, v)
    | .setOperator o => if frozen v.state then (.err .frozen, v) else (.ok, { v with operator := o })
    | .engage => match v.state with | .normal => (.ok, { v with state := .bunker }) | _ => (.err .invalidState, v)
    | .cancelDisengage => match v.state with
      | .disPending _ => (.ok, { v with state := .bunker }) | _ => (.err .invalidState, v)

/-- `i64` subtraction under `overflow-checks = true`. -/
def subI64 (a b : Int) : Option Int := if I64MIN ≤ a - b ∧ a - b ≤ I64MAX then some (a - b) else none

/-- `Vault::finalize`. The `TimelockActive { remaining: unlock_at - now }` subtraction is checked. -/
def finalize (v : Vault) (now : Int) : Outcome × Vault :=
  match v.state with
  | .disPending u =>
    if now < u then (match subI64 u now with | some _ => (.err .timelock, v) | none => (.panic, v))
    else (.ok, { v with state := .normal })
  | .recPending u np =>
    if now < u then (match subI64 u now with | some _ => (.err .timelock, v) | none => (.panic, v))
    else
      let v1 := { v with primary := np, state := .bunker }
      if v1.epoch + 1 > U64MAX then (.err .overflow, v1) else (.ok, { v1 with epoch := v1.epoch + 1 })
  | _ => (.err .nothingToFinalize, v)

/-! ## The requirements -/

/-- `apply` fails only with `insufficient` or `overflow` (used by R2). -/
theorem apply_outcome (v : Vault) (a : Action) (now : Int) :
    (apply v a now).1 = .ok ∨ (apply v a now).1 = .err .insufficient ∨ (apply v a now).1 = .err .overflow := by
  cases a <;> simp only [apply] <;> (try split) <;> simp

/-- R2: each listed rejection (domain, expiry, ttl, epoch, nonce, quorum) leaves the vault unchanged. -/
theorem r2_rejection_unchanged (q : Nat → Intent → Bool) (v v' : Vault) (i : Intent) (now : Int) (e : Err)
    (he : e = .wrongDomain ∨ e = .expired ∨ e = .expiryTooFar ∨ e = .staleEpoch ∨ e = .badNonce ∨ e = .quorum)
    (h : execute q v i now = (.err e, v')) : v' = v := by
  unfold execute at h
  have hap := apply_outcome v i.action now
  repeat' split at h
  all_goals first
    | (cases h; done)
    | (cases h; rfl)
    | (simp at h; done)
    | (obtain ⟨rfl, -⟩ := Prod.mk.inj h; simp at he; done)
    | (obtain ⟨rfl, -⟩ := h; simp at he; done)
    | (rename_i heq; obtain ⟨rfl, rfl⟩ := Prod.mk.inj h; rw [heq] at hap; simp at hap
       rcases hap with rfl | rfl <;> simp at he)

/-- R2, second half: after such a rejection the same vault (so the same nonce) is still there to succeed. -/
theorem r2_nonce_kept (q : Nat → Intent → Bool) (v v' : Vault) (i : Intent) (now : Int)
    (h : execute q v i now = (.err .badNonce, v')) : v'.nonce = v.nonce := by
  have := r2_rejection_unchanged q v v' i now .badNonce (by simp) h
  rw [this]

/-- R3: outside Normal, the operator cannot withdraw, and nothing changes. -/
theorem r3_operator_withdraw_frozen (v : Vault) (to amt : Nat) (hs : v.state ≠ .normal) :
    operatorAction v v.operator (.withdraw to amt) = (.err .frozen, v) := by
  simp [operatorAction, frozen, hs]

/-- R3: outside Normal, the operator cannot change the operator, and nothing changes. -/
theorem r3_operator_setop_frozen (v : Vault) (o : Nat) (hs : v.state ≠ .normal) :
    operatorAction v v.operator (.setOperator o) = (.err .frozen, v) := by
  simp [operatorAction, frozen, hs]

/-- R4 (with the representability precondition the spec leaves implicit): disengage does not finalize early. -/
theorem r4_disengage_not_early (v : Vault) (u now : Int) (hs : v.state = .disPending u) (hlt : now < u)
    (hr : u - now ≤ I64MAX) : finalize v now = (.err .timelock, v) := by
  have hmin : I64MIN ≤ u - now := by unfold I64MIN; omega
  simp [finalize, hs, hlt, subI64, hmin, hr]

/-- R4: recovery does not finalize early (same precondition). -/
theorem r4_recovery_not_early (v : Vault) (u now : Int) (np : Nat) (hs : v.state = .recPending u np)
    (hlt : now < u) (hr : u - now ≤ I64MAX) : finalize v now = (.err .timelock, v) := by
  have hmin : I64MIN ≤ u - now := by unfold I64MIN; omega
  simp [finalize, hs, hlt, subI64, hmin, hr]

/-- R4 refuted as written: with `now` far in the past the subtraction overflows and the call panics. -/
theorem r4_counterexample (v : Vault) (hs : v.state = .disPending 100) :
    (finalize v I64MIN).1 = .panic := by
  simp only [I64MIN, finalize]
  simp_all
  rfl

/-- R5: after finalize, the pending primary is installed, the vault is bunkered, and the epoch is +1. -/
theorem r5_recovery_installs (v v' : Vault) (u now : Int) (np : Nat) (hs : v.state = .recPending u np)
    (hge : u ≤ now) (he : v.epoch < U64MAX) (h : finalize v now = (.ok, v')) :
    v'.primary = np ∧ v'.state = .bunker ∧ v'.epoch = v.epoch + 1 := by
  grind [U64MAX, finalize]

/-- R5: finalize from recovery-pending at the unlock time succeeds when the epoch can be bumped. -/
theorem r5_recovery_succeeds (v : Vault) (u now : Int) (np : Nat) (hs : v.state = .recPending u np)
    (hge : u ≤ now) (he : v.epoch < U64MAX) : (finalize v now).1 = .ok := by
  grind [U64MAX, finalize]

/-- R5: an intent at the old epoch is rejected and does not apply, whatever the quorum says. -/
theorem r5_old_epoch_rejected (q : Nat → Intent → Bool) (v : Vault) (i : Intent) (now : Int)
    (hd : i.chain = v.chain ∧ i.vaultId = v.vaultId) (hx : now ≤ i.expires) (ht : satSub i.expires now ≤ v.ttl)
    (hold : i.epoch + 1 = v.epoch) : execute q v i now = (.err .staleEpoch, v) := by
  grind [satSub, apply, execute]


/-! ## bunker-wire: the compact attester-set encoding inside a signed intent (R8) -/

structure AttesterSet where
  threshold : Nat
  count : Nat
  keys : List Nat   -- five 32-byte keys, as numbers
  deriving DecidableEq, Repr

/-- `AttesterSet::put_compact`: threshold, count, then `members()` = the first `min count 5` keys. -/
def putCompact (s : AttesterSet) : List Nat := s.threshold :: s.count :: s.keys.take (min s.count 5)

/-- `AttesterSet::is_valid` (the parts the encoding depends on): 1 ≤ M ≤ N ≤ 5, five slots, unused slots zero. -/
def valid (s : AttesterSet) : Prop :=
  1 ≤ s.threshold ∧ s.threshold ≤ s.count ∧ s.count ≤ 5 ∧ s.keys.length = 5 ∧ ∀ k ∈ s.keys.drop s.count, k = 0

/-- R8 refuted for the type as written: two different sets, same compact bytes (key beyond `count`). -/
theorem r8_putCompact_not_injective :
    putCompact ⟨1, 1, [1, 2, 0, 0, 0]⟩ = putCompact ⟨1, 1, [1, 0, 0, 0, 0]⟩ ∧
    (⟨1, 1, [1, 2, 0, 0, 0]⟩ : AttesterSet) ≠ ⟨1, 1, [1, 0, 0, 0, 0]⟩ := by decide

/-- R8 holds on valid sets: `put_compact` is injective on sets accepted by `is_valid`. -/
theorem r8_putCompact_injective_on_valid (a b : AttesterSet) (ha : valid a) (hb : valid b)
    (h : putCompact a = putCompact b) : a = b := by
  obtain ⟨-, -, ha5, hal, haz⟩ := ha
  obtain ⟨-, -, hb5, hbl, hbz⟩ := hb
  simp only [putCompact, List.cons.injEq] at h
  obtain ⟨ht, hc, hk⟩ := h
  have hmin : min a.count 5 = a.count := Nat.min_eq_left ha5
  have hminb : min b.count 5 = b.count := Nat.min_eq_left hb5
  rw [hmin, hminb, ← hc] at hk
  have hd : a.keys.drop a.count = b.keys.drop a.count := by
    have e1 : a.keys.drop a.count = List.replicate (a.keys.drop a.count).length 0 :=
      List.eq_replicate_iff.mpr ⟨rfl, haz⟩
    have e2 : b.keys.drop a.count = List.replicate (b.keys.drop a.count).length 0 :=
      List.eq_replicate_iff.mpr ⟨rfl, hc ▸ hbz⟩
    rw [e1, e2]
    simp [hal, hbl]
  have hkeys : a.keys = b.keys := by
    rw [← List.take_append_drop a.count a.keys, ← List.take_append_drop a.count b.keys, hk, hd]
  cases a; cases b; simp_all

end Bunker
