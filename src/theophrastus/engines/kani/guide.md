# Writing a Kani specification

Write Rust code that defines `fn harness()`. It becomes part of a module at the end of the target's file, so it can use the private items and private fields that the file defines at its top level. Name an item of a nested module by its path, such as `inner::name`. The private items of a nested module are out of reach. Do not repeat or change project code, and do not add `#[kani::proof]` or `use super::*`.

## Vocabulary

- `let name: Type = kani::any();` creates a value that stands for every possible value of its type. It works for numbers, `bool`, `char`, arrays, tuples and `Option`.
- `require!(condition, "reason");` states a precondition that callers must meet. Use it only for obligations the documentation or code supports.
- `bound!(condition, "reason");` limits the search to keep it feasible. The verdict is then at most a bounded pass.
- `check!(condition, "claim");` states what must hold. The claim is a short sentence a reader understands without the code.

Kani checks panics, arithmetic overflow, out-of-bounds access and undefined behaviour without being asked.

## Rules

- Build structures field by field with `kani::any()` and state their invariant with `require!`. A value built any other way, such as with `Type::new()`, limits the verdict to what that builds.
- For a slice, create an array of a small fixed size and an arbitrary length, `bound!` the length to the size and pass `&array[..length]`.
- Pass each input to the target as it is or by reference. A constant, a cast, a sum or a copy limits the verdict to the values it can take.
- Leave an input alone until the target has it. Do not assign to it or shadow it, and do not lend it to another function as `&mut` first.
- Give every parameter its own input. The same input in two places only covers equal arguments.
- Call the target in `harness` itself, in plain code or inside `check!`, and on every path. A call in a helper function or a closure limits the verdict, and so does a call that an `if`, a `match`, `&&` or `||` can skip, unless an input that is used for nothing else decides it. A call inside another macro, such as `assert!`, is rejected.
- Loop with `for` over a range. `while` and `loop` might not end and are reported as bounds, and so is a `return`, `break`, `continue` or `?` before the call. A loop around the call limits the verdict to its number of iterations.
- State assumptions with `require!` and `bound!`. `macro_rules!`, `Arbitrary`, another name for `kani` or `kani::assume`, and functions that end the program, such as `exit` and `abort`, are rejected.
- Write every reason and claim as text in quotes on one line, without a backslash.
- Make sure the call to the target can be reached. A harness that no execution takes into the target shows nothing.
- Keep the arithmetic of the harness itself in range, for example with a wider type. An overflow or a panic in the harness is reported as a fault of the specification, not as a counterexample.
- Avoid `String`, `HashMap` and formatting in the harness. They make the search slow.
- Loops and recursion are unwound automatically. Start with `// unwind: 9` on its own line if you know that more than eight iterations or nested calls are needed. The number is at least 1.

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
