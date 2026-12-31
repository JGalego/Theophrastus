import Mathlib.Tactic

/-- Advancing a ring index by one and wrapping stays within the capacity. -/
theorem wrapped_index_in_range (head capacity : ℕ) (h : 0 < capacity) :
    (head + 1) % capacity < capacity :=
  Nat.mod_lt _ h

/-- The sum of the first `n` odd numbers is `n` squared. -/
theorem sum_of_odds (n : ℕ) : ∑ i ∈ Finset.range n, (2 * i + 1) = n ^ 2 := by
  induction n with
  | zero => simp
  | succ n ih => rw [Finset.sum_range_succ, ih]; ring
