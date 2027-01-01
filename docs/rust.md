# Rust

Theophrastus checks Rust with [Kani](https://model-checking.github.io/kani/) and proves contracts with [Verus](https://verus-lang.github.io/verus/guide/).

## Under the hood

**Kani** explores a function for every possible input. The harness becomes a module at the end of the function's file, so it can use the private items at the top level of that file. Panics, arithmetic overflow, out-of-bounds access and undefined behaviour in unsafe code are examined without being asked. A counterexample becomes a unit test, which Theophrastus runs against the real code. A harness that never gets into the function shows nothing, so such a pass is withdrawn.

**Verus** proves contracts for inputs of any size, such as slices of any length. It needs loop invariants, which the model has to find. Theophrastus compares the annotated function with yours token by token and rejects any difference. It also has Verus refuse whatever a proof takes on trust, and withdraws a proof that only holds because no call can meet the preconditions.

If your sources already contain Kani harnesses or Verus contracts, Theophrastus checks those as they are and writes no new specification for them.

## Example

One of the examples finds the largest element of a slice:

```shell
theophrastus verify examples/rust/max_index.rs "The result is the index of a largest element, for a slice of any length."
```

The proof rests on a contract like this one:

```rust
#[verus_spec(best =>
    requires values.len() > 0,
    ensures best < values.len(),
        forall|i: int| 0 <= i < values.len() ==> values[i] <= values[best as int],
)]
```

`theophrastus engines guide kani` and `theophrastus engines guide verus` explain the notations.

## Worth asking for

- "`decode` never panics, whatever the bytes."
- "A bucket never holds more tokens than its capacity."
- "Sorting returns the same elements in ascending order."

## Limits

- **Loops and recursion.** Kani explores up to 256 iterations or nested calls. If the code can go further, the verdict is at most a bounded pass.
- **Counterexamples.** Verus finds none. If it cannot prove a contract, the verdict is inconclusive.
- **Dependencies.** The engines run without network access, so crates that are not part of your sources cannot be fetched.
- **Concurrency.** Neither engine examines threads here.
- **The standard library.** Verus relies on its own specifications of it, and the report says so.
- **Build scripts and macros.** Cargo runs a package's build script and its procedural macros in the container that also produces the verdict. The container protects your machine from them. It does not protect the verdict of a package that was written to deceive.
