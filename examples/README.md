# Examples

Small programs to try Theophrastus on. The comments in the code only describe the intended behaviour, so that neither a reader nor a model learns the answer from them.

| File | What Theophrastus should find |
| --- | --- |
| `c/ring_buffer.c` | Correct. `ring_push` and `ring_pop` keep the invariant stated in the header. |
| `c/binary_search.c` | Correct. The result is an index of the key or -1. |
| `c/moving_average.c` | Defect. The sum overflows for large readings. |
| `cpp/bounded_stack.cpp` | Defect. The guard in `push` admits one element too many, which writes past the array. |
| `rust/token_bucket.rs` | Correct. The bucket never holds more than its capacity. |
| `rust/checksum.rs` | Defect. The running sum overflows, although the comment promises a sum modulo 256. |
| `rust/max_index.rs` | Correct for non-empty slices of any length. |
| `verilog/arbiter.v` | Correct. At most one grant is active. |
| `verilog/fifo_level.v` | Defect. A write is accepted while the FIFO is full. |
| `lean/Wraparound.lean` | Correct. Both theorems are proved. |
