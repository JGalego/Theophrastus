# Writing a CBMC specification

Write C code that defines `void harness(void)`. The harness declares arbitrary inputs, states what callers guarantee, calls the target and checks the result. It is compiled together with the unmodified source file of the target, so every type, macro and function in that file is available. Do not repeat or change project code.

## Vocabulary

- `INPUT(type, name);` declares a variable that holds every possible value of its type. It does so inside `harness` only. At the top of the file or with `static` the variable starts at zero.
- `INPUT_ARRAY(type, name, size);` declares an array with arbitrary contents, under the same condition.
- `REQUIRE(condition, "reason");` states a precondition that callers must meet. Use it only for obligations the documentation or code supports.
- `BOUND(condition, "reason");` limits the search to keep it feasible. The verdict is then at most a bounded pass.
- `CHECK(condition, "claim");` states what must hold. The claim is a short sentence a reader understands without the code.

Write every reason and claim as text in quotes on one line, without a backslash.

CBMC checks memory safety, division by zero, invalid shifts and signed overflow without being asked.

## Rules

- Call the target in `harness` itself and on every path. A call through a helper function limits the verdict, and so does a call that an `if`, a `switch`, `?:`, `&&` or `||` can skip, unless an input that is used for nothing else decides it. A call through a pointer is rejected.
- Pass each input to the target as it is, or as `&name` when the target takes a pointer. A constant, a cast, a sum, a copy or an element of an array limits the verdict to the values it can take.
- Leave an input alone until the target has it. Do not assign to it, and do not pass its address or a member of it to another function first. After the call you may.
- Give every parameter its own input. The same input in two places only covers equal arguments.
- Declare structures with `INPUT` and constrain their fields with `REQUIRE`.
- For a pointer and a length, declare an array of a small fixed size and `BOUND` the length to it. To cover every length, allocate `type *name = malloc(length * sizeof(type));` with an `INPUT` as the length. Any other size is a bound, and so is `calloc`.
- Fill allocated memory from inputs if its contents matter, with one input for each place and for nothing else. Otherwise running a counterexample does not reproduce them.
- Never declare a pointer with `INPUT`. An arbitrary pointer points nowhere.
- Write a loop as `for (int i = 0; i < limit; i++)` and change neither `i` nor the limit in its body. Any other loop might not end and is reported as a bound. A loop around the call limits the verdict to its number of iterations, unless its limit is an input that is used for nothing else.
- A `return`, `break` or `continue` before the call of the target is a bound too. `goto` is rejected, and so are functions that end the program, such as `exit` and `abort`.
- State assumptions with `REQUIRE` and `BOUND`. The only directive is `#include` of a header, so define no macros.
- If the sources call a function they do not define, define it in the specification with the weakest behaviour that is realistic. Do not define a function under the name of one in the project, and use the name of the target for nothing but the call.
- Include the header of every library function you call, such as `<stdlib.h>` for `malloc`.
- Loops and recursion are unwound automatically. Start with `// unwind: 9` on its own line if you know that more than eight iterations or nested calls are needed. The number is at least 1.
- More checks can be enabled with `// checks: memory-leak, unsigned-overflow, conversion, pointer-overflow, float-overflow, nan`.

## Example

```c
void harness(void) {
    INPUT_ARRAY(int, values, 8);
    INPUT(int, length);
    INPUT(int, key);
    BOUND(0 <= length && length <= 8, "array length");
    for (int i = 0; i + 1 < length; i++) {
        REQUIRE(values[i] <= values[i + 1], "the array is sorted");
    }
    int found = binary_search(values, length, key);
    CHECK(found == -1 || values[found] == key, "a result is an index of the key");
}
```
