# C and C++

Theophrastus checks C with [CBMC](https://www.cprover.org/cbmc/) and C++ with [ESBMC](https://esbmc.org). It also uses ESBMC for threads and for loops without a fixed limit.

## Under the hood

Your source file is compiled unchanged, together with a harness. The harness declares inputs that stand for every possible value, states what callers guarantee, calls the function and checks the result. The engine then looks for inputs that break a check. Theophrastus reads the harness first and reports whatever keeps an input from reaching the function with every value, such as a constant, a condition around the call or a loop.

These are examined without being asked:

- reading or writing out of bounds, null and dangling pointers
- signed overflow, division by zero and invalid shifts
- memory leaks, with ESBMC

When an engine finds a violation, Theophrastus compiles the code with GCC and its sanitizers and runs it with the values found. The report says whether that reproduced it.

A function that already calls `__CPROVER_assert`, `__CPROVER_assume` or their counterparts in ESBMC is a specification of yours. Theophrastus checks it as it is and writes no new one for it.

## Example

One of the examples computes a moving average. Ask whether it stays in range:

```shell
theophrastus verify examples/c/moving_average.c "Is the average always between the smallest and the largest reading?"
```

Try the bug behind Heartbleed in the [playground](https://theophrastus.fun/playground/#heartbleed), which runs CBMC in your browser. To write a specification for your own code, run `theophrastus engines guide cbmc` or `theophrastus engines guide esbmc`. The [quick start](https://github.com/JGalego/Theophrastus#quick-start) has a complete one.

## Worth asking for

- "`parse` never reads beyond `length` bytes."
- "The buffer is empty after as many calls to `pop` as to `push`."
- "Two threads that call `transfer` never change the total."

## Limits

- **Loops and recursion.** CBMC explores up to 256 iterations or nested calls. If the code can go further, the verdict is at most a bounded pass. ESBMC can prove some loops by induction.
- **Arrays and lengths.** An array of a fixed size in the harness is a bound, which the report lists. A buffer whose length is an input covers every length.
- **Threads.** ESBMC limits how often threads switch, so a pass is always bounded.
- **Platform.** The engines assume 64-bit Linux with a 32-bit `int`.
- **Missing code.** A function whose source is missing is replaced by a stub, which the report lists.
- **Build systems.** Theophrastus does not run your build. Generated headers and special compiler flags are not taken into account.
