# Lean

Some questions are about mathematics and not about code. Theophrastus uses [Lean 4](https://lean-lang.org) with [Mathlib](https://leanprover-community.github.io) for them.

## Existing proofs

If you submit Lean files, Theophrastus compiles them and reports every theorem you wrote. A proof that relies on `sorry`, on `native_decide` or on an axiom of its own is inconclusive, and the report names what is missing.

A file is checked as a whole, so its name appears twice:

```shell
cd examples/lean
theophrastus check lean Wraparound.lean Wraparound.lean
```

## How a proof is checked

Lean runs what a file says while it compiles it. A macro, a tactic or an `#eval` can be any program, so nothing that a compilation prints can be believed.

Theophrastus therefore compiles a file in one container and judges it in another. The second container receives the compiled modules and none of the sources. It loads Lean and Mathlib, reads the modules as data and has the kernel check every declaration in them. The theorems in the report and the axioms they rely on come from what the kernel accepted there.

The report states each theorem as the kernel holds it, in the notation of Lean and Mathlib. Notation that the file defines does not appear, so a statement cannot hide behind it.

## Models of your code

For an algorithm, the model can write definitions that mirror the code and prove theorems about them. Such a proof is about the definitions. That they match your code is not verified, and the report lists it as an assumption.

`theophrastus engines guide lean` explains what a specification may contain.

## Limits

- Only Mathlib and the files you submit are available. Other packages are not.
- A failed proof never refutes a statement.
- A theorem whose hypotheses contradict each other is true but says nothing. Lean does not warn about it, so read the statement in the report.
- A statement means what its definitions say. The report prints the statement and not the definitions, so read them in a file you did not write.
- The second container trusts Lean to read a compiled module safely. A module that was built to break that reader is beyond what the check defends against.
