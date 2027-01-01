# Verilog

Theophrastus checks Verilog with [SymbiYosys](https://symbiyosys.readthedocs.io), which combines Yosys with several solvers.

## Under the hood

The specification is inserted at the end of your module, so it can read every signal. It cannot drive any of them. Macros, directives and `restrict` are rejected in it, so that every assumption reaches the report. The solvers then try to prove that no reachable state violates it, for traces of any length. If one exists, you get the waveform, and Theophrastus simulates the design with [Icarus Verilog](https://steveicarus.github.io/iverilog/) to confirm it.

## Example

One of the examples is a FIFO that counts how full it is:

```shell
theophrastus verify examples/verilog/fifo_level.v "The level never exceeds eight."
```

The specification for it is short:

```verilog
reg started = 0;
always @(posedge clk) begin
    started <= 1;
    if (!started) assume (rst); // the design starts in reset
    if (started) assert (level <= 4'd8);
end
```

Try it in the [playground](https://theophrastus.fun/playground/#fifo-counter), which runs Yosys in your browser. `theophrastus engines guide sby` explains the notation.

## Worth asking for

- "At most one grant is active."
- "A request is granted within four cycles."
- "The FIFO never accepts a write while it is full."

## Limits

- **Reset.** Registers without an initial value start with any value. Say how your design is reset.
- **Depth.** If the solvers find no proof for traces of any length, they examine the first 20 cycles and the verdict is a bounded pass. Start a specification with `// depth: 40` to examine more.
- **Parameters.** They keep their default values, so the verdict is at most a bounded pass. The report lists them.
- **Several clocks.** The solvers treat them as independent.
- **Assertions.** Only immediate assertions are supported. The open-source front end does not read sequences such as `a |-> ##1 b`.
- **Liveness.** "Eventually" cannot be proved. Ask for a number of cycles instead.
- **Timing.** Delays and analogue behaviour are out of reach.
- **File names.** A path with a space or another character that Yosys gives a meaning to is unsupported. Rename the file.
