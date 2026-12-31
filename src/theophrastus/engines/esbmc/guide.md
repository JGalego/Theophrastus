# Writing an ESBMC specification

Write C or C++ code, in the language of the target, that defines `void harness()`. The harness declares arbitrary inputs, states what callers guarantee, calls the target and checks the result. It is compiled together with the unmodified source file of the target, so every type and function in that file is available. Do not repeat or change project code.

## Vocabulary

- `INPUT(type, name);` declares a variable that holds every possible value of its type. Use it for numbers, booleans, enumerations and plain structures.
- `INPUT_ARRAY(type, name, size);` declares an array with arbitrary contents.
- `REQUIRE(condition, "reason");` states a precondition that callers must meet. Use it only for obligations the documentation or code supports.
- `BOUND(condition, "reason");` limits the search to keep it feasible. The verdict is then at most a bounded pass.
- `CHECK(condition, "claim");` states what must hold. The claim is a short sentence a reader understands without the code.

ESBMC checks memory safety, leaks, division by zero, invalid shifts and signed overflow without being asked.

## Rules

- Construct C++ objects normally and drive them through their public methods. Private members are not accessible.
- To cover every history of an object, loop `for (unsigned i = 0; i < operations; i++)` where `operations` is an `INPUT` without a `BOUND`, choose an operation with an `INPUT(bool, ...)` declared inside the loop, and `CHECK` the invariant at the end of the loop body. ESBMC can prove such loops by induction when the claim itself is inductive.
- Call the target with inputs, not constants. A constant limits the verdict to that value.
- Never declare a pointer with `INPUT`. An arbitrary pointer points nowhere.
- If the sources call a function they do not define, define it in the specification with the weakest behaviour that is realistic.

## Threads

For a concurrency property, include `<pthread.h>`, start two threads that call the target on shared state, join both and check the result. ESBMC examines every interleaving with a growing number of switches between threads and also reports data races. Start with `// contexts: 3` on its own line to begin with more switches and `// unwind: 4` to limit loops.

## Example

```cpp
void harness() {
    BoundedStack stack;
    INPUT(unsigned, operations);
    for (unsigned i = 0; i < operations; i++) {
        INPUT(bool, add);
        INPUT(int, value);
        if (add) stack.push(value); else stack.pop(value);
        CHECK(stack.size() <= BoundedStack::kCapacity, "size never exceeds the capacity");
    }
}
```
