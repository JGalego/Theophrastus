# Writing an ESBMC specification

Write C or C++ code, in the language of the target, that defines `void harness()`. The harness declares arbitrary inputs, states what callers guarantee, calls the target and checks the result. It is compiled together with the unmodified source file of the target, so every type and function in that file is available. Do not repeat or change project code.

## Vocabulary

- `INPUT(type, name);` declares a variable that holds every possible value of its type. Use it for numbers, booleans, enumerations and plain structures, and only inside `harness`.
- `INPUT_ARRAY(type, name, size);` declares an array with arbitrary contents, under the same condition.
- `REQUIRE(condition, "reason");` states a precondition that callers must meet. Use it only for obligations the documentation or code supports.
- `BOUND(condition, "reason");` limits the search to keep it feasible. The verdict is then at most a bounded pass.
- `CHECK(condition, "claim");` states what must hold. The claim is a short sentence a reader understands without the code.

Write every reason and claim as text in quotes on one line, without a backslash.

ESBMC checks memory safety, leaks, division by zero, invalid shifts and signed overflow without being asked.

## Rules

- Construct C++ objects normally and drive them through their public methods. Private members are not accessible.
- To cover every history of an object, loop `for (unsigned i = 0; i < operations; i++)` where `operations` is an `INPUT` that is used for nothing else, choose an operation with an `INPUT(bool, ...)` declared inside the loop, and `CHECK` the invariant at the end of the loop body. ESBMC can prove such loops by induction when the claim itself is inductive.
- Call the target in `harness` itself and on every path. A call through a helper function limits the verdict, and so does a call that an `if`, a `switch`, `?:`, `&&` or `||` can skip, unless an input that is used for nothing else decides it. A call through a pointer is rejected.
- Pass each input to the target as it is, or as `&name` when the target takes a pointer. A constant, a cast, a sum, a copy or an element of an array limits the verdict to the values it can take.
- Leave an input alone until the target has it. Do not assign to it, and do not pass its address or a member of it to another function first. In C++, do not pass the input itself to another function first either, because that function may take a reference. After the call you may.
- Give every parameter its own input. The same input in two places only covers equal arguments. To cover both one object and two, choose between the two calls with an `INPUT(bool, ...)` that is used for nothing else.
- To cover every length of a buffer, allocate `type *name = malloc(length * sizeof(type));` with an `INPUT` as the length. Any other size is a bound, and so are `calloc` and an array of a fixed size.
- Never declare a pointer with `INPUT`. An arbitrary pointer points nowhere.
- Write a loop as `for (int i = 0; i < limit; i++)` and change neither `i` nor the limit in its body. Any other loop might not end and is reported as a bound. A loop around the call limits the verdict to its number of iterations, unless its limit is an input that is used for nothing else.
- A `return`, `break` or `continue` before the call of the target is a bound too. `goto` and `throw` are rejected, and so are functions that end the program, such as `exit` and `abort`.
- State assumptions with `REQUIRE` and `BOUND`. The only directive is `#include` of a header, so define no macros.
- If the sources call a function they do not define, define it in the specification with the weakest behaviour that is realistic. Do not define a function under the name of one in the project, and use the name of the target for nothing but the call.

## Threads

For a concurrency property, include `<pthread.h>`, start two threads that call the target on shared state, join both and check the result. ESBMC examines every interleaving with a growing number of switches between threads and also reports data races. Start with `// contexts: 3` on its own line to begin with more switches and `// unwind: 4` to limit loops. Both numbers are at least 1. Because the threads call the target and the search is limited, the verdict is at most a bounded pass.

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
