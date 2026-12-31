# Writing a CBMC specification

Write C code that defines `void harness(void)`. The harness declares arbitrary inputs, states what callers guarantee, calls the target and checks the result. It is compiled together with the unmodified source file of the target, so every type, macro and function in that file is available. Do not repeat or change project code.

## Vocabulary

- `INPUT(type, name);` declares a variable that holds every possible value of its type.
- `INPUT_ARRAY(type, name, size);` declares an array with arbitrary contents.
- `REQUIRE(condition, "reason");` states a precondition that callers must meet. Use it only for obligations the documentation or code supports.
- `BOUND(condition, "reason");` limits the search to keep it feasible. The verdict is then at most a bounded pass.
- `CHECK(condition, "claim");` states what must hold. The claim is a short sentence a reader understands without the code.

CBMC checks memory safety, division by zero, invalid shifts and signed overflow without being asked.

## Rules

- Call the target with inputs, not constants. A constant limits the verdict to that value.
- Declare structures with `INPUT` and constrain their fields with `REQUIRE`. Pass their address when the target takes a pointer.
- For a pointer and a length, declare an array of a small fixed size and `BOUND` the length to it.
- Never declare a pointer with `INPUT`. An arbitrary pointer points nowhere.
- If the sources call a function they do not define, define it in the specification with the weakest behaviour that is realistic.
- Include the header of every library function you call, such as `<stdlib.h>` for `malloc`.
- Fill allocated memory from inputs if its contents matter. Otherwise running a counterexample does not reproduce them.
- Loops are unwound automatically. Start with `// unwind: 9` on its own line if you know that more than eight iterations are needed.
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
