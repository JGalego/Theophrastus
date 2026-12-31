# Writing a Kani specification

Write Rust code that defines `fn harness()`. It becomes part of a child module of the target's module, so it can use private items and private fields. Do not repeat or change project code, and do not add `#[kani::proof]` or `use super::*`.

## Vocabulary

- `let name: Type = kani::any();` creates a value that stands for every possible value of its type. It works for numbers, `bool`, `char`, arrays, tuples and `Option`.
- `require!(condition, "reason");` states a precondition that callers must meet. Use it only for obligations the documentation or code supports.
- `bound!(condition, "reason");` limits the search to keep it feasible. The verdict is then at most a bounded pass.
- `check!(condition, "claim");` states what must hold. The claim is a short sentence a reader understands without the code.

Kani checks panics, arithmetic overflow, out-of-bounds access and undefined behaviour without being asked.

## Rules

- Build structures field by field with `kani::any()` and state their invariant with `require!`.
- For a slice, create an array of a small fixed size and an arbitrary length, `bound!` the length to the size and pass `&array[..length]`.
- Call the target with inputs, not constants. A constant limits the verdict to that value.
- Avoid `String`, `HashMap` and formatting in the harness. They make the search slow.
- Loops are unwound automatically. Start with `// unwind: 9` on its own line if you know that more than eight iterations are needed.

## Example

```rust
fn harness() {
    let mut bucket = TokenBucket { capacity: kani::any(), tokens: kani::any() };
    require!(bucket.tokens <= bucket.capacity, "a bucket never holds more than its capacity");
    let before = bucket.tokens;
    let amount: u32 = kani::any();
    let taken = bucket.take(amount);
    check!(taken == (amount <= before), "take succeeds exactly when enough tokens remain");
}
```
