/-! R1 model: `verify_quorum` (bunker-core/src/lib.rs:232). `sigOk` abstracts the assumed `verify` contract. -/
namespace BunkerR1

structure Approval where
  slot : Nat
  scheme : Nat
  sigOk : Bool
deriving DecidableEq, Repr

inductive QErr | unknownSlot | duplicate | wrongScheme | missing | badSig
deriving DecidableEq, Repr

/-- First loop of `verify_quorum`: slot range, `seen` duplicate check, scheme check. -/
def scan (sch : Nat → Nat) : List Approval → List Nat → Except QErr (List Nat)
  | [], seen => .ok seen
  | a :: as, seen =>
    if 3 ≤ a.slot then .error .unknownSlot
    else if a.slot ∈ seen then .error .duplicate
    else if a.scheme ≠ sch a.slot then .error .wrongScheme
    else scan sch as (a.slot :: seen)

def verifyQuorum (sch : Nat → Nat) (aps : List Approval) : Except QErr Unit :=
  match scan sch aps [] with
  | .error e => .error e
  | .ok seen =>
    if ¬ (0 ∈ seen ∧ 1 ∈ seen ∧ 2 ∈ seen) then .error .missing
    else if aps.all (·.sigOk) then .ok () else .error .badSig

/-- Characterisation of the structural loop. -/
theorem scan_ok (sch : Nat → Nat) : ∀ (aps : List Approval) (seen : List Nat),
    (∃ r, scan sch aps seen = .ok r) ↔
      ((∀ a ∈ aps, a.slot < 3 ∧ a.scheme = sch a.slot) ∧ (aps.map (·.slot)).Nodup ∧
        ∀ a ∈ aps, a.slot ∉ seen) := by
  intro aps
  induction aps with
  | nil => intro seen; simp [scan]
  | cons a as ih =>
    intro seen
    simp only [scan]
    by_cases h1 : 3 ≤ a.slot
    · rw [if_pos h1]
      constructor
      · rintro ⟨r, hr⟩; cases hr
      · rintro ⟨h, -, -⟩; have := (h a (by simp)).1; omega
    · by_cases h2 : a.slot ∈ seen
      · rw [if_neg h1, if_pos h2]
        constructor
        · rintro ⟨r, hr⟩; cases hr
        · rintro ⟨-, -, h⟩; exact absurd h2 (h a (by simp))
      · by_cases h3 : a.scheme ≠ sch a.slot
        · rw [if_neg h1, if_neg h2, if_pos h3]
          constructor
          · rintro ⟨r, hr⟩; cases hr
          · rintro ⟨h, -, -⟩; exact absurd (h a (by simp)).2 h3
        · rw [if_neg h1, if_neg h2, if_neg h3]
          rw [ih]
          simp only [List.mem_cons, List.map_cons, List.nodup_cons, List.mem_map]
          constructor
          · rintro ⟨hA, hN, hS⟩
            refine ⟨?_, ⟨?_, hN⟩, ?_⟩
            · intro b hb; rcases hb with rfl | hb
              · exact ⟨by omega, by simpa using h3⟩
              · exact hA b hb
            · rintro ⟨b, hb, hbs⟩; exact hS b hb (Or.inl hbs)
            · intro b hb; rcases hb with rfl | hb
              · exact h2
              · exact fun h => hS b hb (Or.inr h)
          · rintro ⟨hA, ⟨hN1, hN⟩, hS⟩
            refine ⟨fun b hb => hA b (Or.inr hb), hN, ?_⟩
            intro b hb hc; rcases hc with hc | hc
            · exact hN1 ⟨b, hb, hc⟩
            · exact hS b (Or.inr hb) hc

theorem scan_result (sch : Nat → Nat) : ∀ (aps : List Approval) (seen r : List Nat),
    scan sch aps seen = .ok r → ∀ s, s ∈ r ↔ (s ∈ seen ∨ ∃ a ∈ aps, a.slot = s) := by
  intro aps
  induction aps with
  | nil => intro seen r h; simp [scan] at h; subst h; simp
  | cons a as ih =>
    intro seen r h s
    simp only [scan] at h
    split at h; · cases h
    split at h; · cases h
    split at h; · cases h
    rw [ih _ _ h s]
    simp only [List.mem_cons]
    constructor
    · rintro ((rfl | hs) | ⟨b, hb, rfl⟩)
      · exact Or.inr ⟨a, by simp, rfl⟩
      · exact Or.inl hs
      · exact Or.inr ⟨b, by simp [hb], rfl⟩
    · rintro (hs | ⟨b, hb, rfl⟩)
      · exact Or.inl (Or.inr hs)
      · rcases hb with rfl | hb
        · exact Or.inl (Or.inl rfl)
        · exact Or.inr ⟨b, hb, rfl⟩

/-- R1: Ok iff exactly one approval per slot 0,1,2 (any order), matching schemes, all signatures valid. -/
theorem r1_quorum (sch : Nat → Nat) (aps : List Approval) :
    verifyQuorum sch aps = .ok () ↔
      ((aps.map (·.slot)).Nodup ∧ (∀ s, s < 3 → ∃ a ∈ aps, a.slot = s) ∧
        ∀ a ∈ aps, a.slot < 3 ∧ a.scheme = sch a.slot ∧ a.sigOk = true) := by
  unfold verifyQuorum
  have hok := scan_ok sch aps []
  split
  · rename_i e he
    simp only [reduceCtorEq, false_iff]
    rintro ⟨hN, -, hA⟩
    obtain ⟨r, hr⟩ := hok.mpr ⟨fun a ha => ⟨(hA a ha).1, (hA a ha).2.1⟩, hN, by simp⟩
    rw [hr] at he; cases he
  · rename_i seen hs
    have hmem := scan_result sch aps [] seen hs
    obtain ⟨hA, hN, -⟩ := hok.mp ⟨seen, hs⟩
    simp only [List.not_mem_nil, false_or] at hmem
    split
    · rename_i hmiss
      simp only [reduceCtorEq, false_iff]
      rintro ⟨-, hP, -⟩
      exact hmiss ⟨(hmem 0).mpr (hP 0 (by omega)), (hmem 1).mpr (hP 1 (by omega)),
        (hmem 2).mpr (hP 2 (by omega))⟩
    · rename_i hpres
      simp only [Classical.not_not] at hpres
      split
      · rename_i hall
        simp only [List.all_eq_true] at hall
        simp only [true_iff]
        refine ⟨hN, ?_, fun a ha => ⟨(hA a ha).1, (hA a ha).2, hall a ha⟩⟩
        intro s hs3
        have : s = 0 ∨ s = 1 ∨ s = 2 := by omega
        rcases this with rfl | rfl | rfl
        · exact (hmem 0).mp hpres.1
        · exact (hmem 1).mp hpres.2.1
        · exact (hmem 2).mp hpres.2.2
      · rename_i hall
        simp only [reduceCtorEq, false_iff]
        rintro ⟨-, -, h⟩
        apply hall
        simp only [List.all_eq_true]
        exact fun a ha => (h a ha).2.2

end BunkerR1
