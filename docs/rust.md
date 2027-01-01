# Rust

Theophrastus checks Rust with [Kani](https://model-checking.github.io/kani/) and proves contracts with [Verus](https://verus-lang.github.io/verus/guide/).

## Under the hood

**Kani** explores a function for every possible input. The harness becomes a child of the function's module, so it can use private items. Panics, arithmetic overflow, out-of-bounds access and undefined behaviour in unsafe code are examined without being asked. A counterexample becomes a unit test, which Theophrastus runs against the real code.

**Verus** proves contracts for inputs of any size, such as slices of any length. It needs loop invariants, which the model has to find. Theophrastus compares the annotated function with yours token by token and rejects any difference.

If your sources already contain Kani harnesses or Verus contracts, Theophrastus checks those as they are and writes no new specification for them.

## Example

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

- **Loops.** Kani explores up to 256 iterations. If a loop can run longer, the verdict is at most a bounded pass.
- **Counterexamples.** Verus finds none. If it cannot prove a contract, the verdict is inconclusive.
- **Dependencies.** The engines run without network access, so crates that are not part of your sources cannot be fetched.
- **Concurrency.** Neither engine examines threads here.
- **The standard library.** Verus relies on its own specifications of it, and the report says so.
