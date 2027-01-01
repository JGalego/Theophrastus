# Lean

Some questions are about mathematics and not about code. Theophrastus uses [Lean 4](https://lean-lang.org) with [Mathlib](https://leanprover-community.github.io) for them.

## Existing proofs

If you submit Lean files, Theophrastus compiles them, has the kernel check every declaration once more and reports every theorem you wrote. A proof that relies on `sorry`, on `native_decide` or on an axiom of its own is inconclusive, and the report names what is missing.

A file is checked as a whole, so its name appears twice:

```shell
cd examples/lean
theophrastus check lean Wraparound.lean Wraparound.lean
```

## Models of your code

For an algorithm, the model can write definitions that mirror the code and prove theorems about them. Such a proof is about the definitions. That they match your code is not verified, and the report lists it as an assumption.

`theophrastus engines guide lean` explains what a specification may contain.

## Limits

- Only Mathlib and the files you submit are available. Other packages are not.
- A failed proof never refutes a statement.
- A theorem whose hypotheses contradict each other is true but says nothing. Lean does not warn about it, so read the statement in the report.
- Whatever runs a program while Lean reads a file or changes the language, such as `#eval`, `macro` and `elab`, is rejected in a specification. A file of yours that uses one is unsupported. The words count wherever they stand, also in a comment.
- Lean runs tactics while it compiles, and the screening above knows the usual ways to run a program from one, not every way. Do not rely on a proof from a file that was written to deceive.
