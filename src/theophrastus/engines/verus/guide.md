# Writing a Verus specification

Repeat the target function exactly as it is in the source and attach its contract as attributes. The adapter removes the annotations, compares the rest with the source token by token and rejects any difference. Repeat a method inside its `impl` block. Do not repeat the rest of the file.

## Vocabulary

- `#[verus_spec(result => requires A, B, ensures C, D,)]` above the function states preconditions and postconditions. `result` names the return value. Leave out `result =>` if there is none.
- `#[verus_spec(invariant A, B, decreases E,)]` directly above a `while` loop states what holds before every iteration and a value that shrinks towards zero.
- `proof! { assert(A); }` inside a body gives the prover an intermediate step. Every assertion is itself proved.
- `verus! { spec fn name(...) -> bool { ... } }` next to the function defines vocabulary for contracts. `proof fn` defines a lemma, which needs a proof.

Verus proves the absence of overflow, out-of-bounds access and endless loops together with the contract. If the code calls other project functions, repeat them with contracts too.

## Rules

- `assume`, `admit`, `external_body`, axioms and `verifier` attributes are rejected, also under another name. Verus itself is asked to refuse what is taken on trust.
- Every attribute other than `#[verus_spec]` counts as code. Keep those of the source, such as `#[inline]`, and add none.
- Some call must meet the preconditions and return. A proof that holds because none does is withdrawn as vacuous.
- Specifications use mathematical integers. Convert with `as int` and write `values@` or `values[i]` with `i: int` for the contents of a slice.
- An invariant must bound every index the loop body uses and must imply the postcondition once the loop ends.
- For a parameter `x: &mut T`, write `old(x)` for the value before the call and `final(x)` for the value after it.
- Private fields of a public type cannot appear in the contract of a public function. Define `verus! { impl Type { pub closed spec fn valid(&self) -> bool { ... } } }` and use that instead.

## Example

```rust
#[verus_spec(best =>
    requires values.len() > 0,
    ensures best < values.len(),
        forall|i: int| 0 <= i < values.len() ==> values[i] <= values[best as int],
)]
pub fn max_index(values: &[u64]) -> usize {
    let mut best = 0;
    let mut index = 1;
    #[verus_spec(
        invariant best < values.len(), 1 <= index <= values.len(),
            forall|i: int| 0 <= i < index ==> values[i] <= values[best as int],
        decreases values.len() - index,
    )]
    while index < values.len() {
        if values[index] > values[best] {
            best = index;
        }
        index += 1;
    }
    best
}
```
