# Writing a Lean specification

Write a complete Lean 4 file. Model the algorithm with definitions, state its properties as theorems and prove them. Mathlib is available. Begin with `import Mathlib.Tactic` or a more specific module.

The theorems hold for the model you write, not for the original code. Keep the model as close to the code as possible, use the names from the code and mention in a comment which lines each definition represents.

## Vocabulary

- `def` defines the model. Use `Nat` or `Int` for mathematical values and `BitVec 32`, `UInt32` or `% 2 ^ 32` where the code wraps around.
- `theorem name (inputs) (assumptions) : statement := by tactics` states and proves a property.
- `omega` proves linear integer arithmetic, `simp` simplifies, `decide` evaluates finite cases, `ring` proves polynomial identities, `positivity` proves signs and `induction` handles recursion.

## Rules

- `sorry` leaves a proof unfinished, and the verdict is then inconclusive.
- `axiom` states something without a proof, and the verdict is then inconclusive.
- `native_decide` trusts the compiler in place of a proof, and the verdict is then inconclusive. Use `decide`.
- Whatever runs a program while Lean reads the file, or changes the language, is rejected wherever it stands, also in a comment, so do not mention these words there. That covers `run_cmd`, `run_tac`, `by_elab`, `#eval`, `macro`, `syntax`, `elab`, `simproc` and `initialize`, and attributes such as `implemented_by`, `extern`, `init` and `tactic`. `notation` and `infix` are allowed.
- Options whose name begins with `debug.` are rejected.
- Only the theorems and lemmas you write are reported. Those that Lean generates for a `structure` or an `inductive` are not.
- After the file compiles, the kernel checks every declaration once more.

## Example

```lean
import Mathlib.Tactic

/-- Models `ring->head = (ring->head + 1) % RING_CAPACITY;`. -/
def advance (head capacity : ℕ) : ℕ := (head + 1) % capacity

theorem advance_in_range (head capacity : ℕ) (h : 0 < capacity) :
    advance head capacity < capacity :=
  Nat.mod_lt _ h
```
