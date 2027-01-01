# Examples

Small programs to try Theophrastus on. The comments in the code only describe the intended behaviour, so that neither a reader nor a model learns the answer from them.

| File | What Theophrastus should find |
| --- | --- |
| `quickstart/binary_search.c` | Defect. The midpoint overflows for huge arrays. Its specification is next to it. |
| `c/ring_buffer.c` | Correct. `ring_push` and `ring_pop` keep the invariant stated in the header. |
| `c/binary_search.c` | Correct for a length that is not negative. The result is an index of the key or -1. |
| `c/moving_average.c` | Defect. The sum overflows for large readings. |
| `c/heartbleed.c` | Defect. The response can contain memory that was never part of the request, like [CVE-2014-0160](https://nvd.nist.gov/vuln/detail/cve-2014-0160). |
| `c/leap_year.c` | Defect. The fast version disagrees about years such as 2100. |
| `cpp/bounded_stack.cpp` | Defect. The guard in `push` admits one element too many, which writes past the array. |
| `cpp/transfer.cpp` | Defect. A transfer to the same account creates money, and a large one makes the receiving balance wrap around. |
| `rust/token_bucket.rs` | Correct. The bucket never holds more than its capacity. |
| `rust/checksum.rs` | Defect. The running sum overflows, although the comment promises a sum modulo 256. |
| `rust/max_index.rs` | Correct for non-empty slices of any length. |
| `rust/order_book.rs` | Defect. Rounding down gives small orders away for free. |
| `verilog/arbiter.v` | Correct. At most one grant is active. |
| `verilog/fifo_level.v` | Defect. A write is accepted while the FIFO is full. |
| `lean/Wraparound.lean` | Correct. The theorems are proved. |
