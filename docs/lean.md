# Lean

Some questions are about mathematics and not about code. Theophrastus uses [Lean 4](https://lean-lang.org) with [Mathlib](https://leanprover-community.github.io) for them.

## Existing proofs

If you submit Lean files, Theophrastus compiles them and reports every theorem. A proof that relies on `sorry` or on an axiom of its own is inconclusive, and the report names what is missing.

A file is checked as a whole, so its name appears twice:

```shell
cd examples/lean
theophrastus check lean Wraparound.lean Wraparound.lean
```

## Models of your code

For an algorithm, the model can write definitions that mirror the code and prove theorems about them. Such a proof is about the definitions. That they match your code is not verified, and the report says so as a limitation.

`theophrastus engines guide lean` explains what a specification may contain.

## Limits

- Only Mathlib and the files you submit are available. Other packages are not.
- A failed proof never refutes a statement.
- A theorem whose hypotheses contradict each other is true but says nothing. Lean does not warn about it, so read the statement in the report.
- Commands that run programs, such as `#eval`, are rejected in specifications.
