# Verilog

Theophrastus checks Verilog with [SymbiYosys](https://symbiyosys.readthedocs.io), which combines Yosys with several solvers.

## Under the hood

The specification is inserted at the end of your module, so it can read every signal. It cannot drive any of them. The solvers then try to prove that no reachable state violates it, for traces of any length. If one exists, you get the waveform, and Theophrastus simulates the design with [Icarus Verilog](https://steveicarus.github.io/iverilog/) to confirm it.

## Example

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

Try it in the [playground](https://jgalego.github.io/Theophrastus/playground/#fifo-counter), which runs Yosys in your browser. `theophrastus engines guide sby` explains the notation.

## Worth asking for

- "At most one grant is active."
- "A request is granted within four cycles."
- "The FIFO never accepts a write while it is full."

## Limits

- **Reset.** Registers without an initial value start with any value. Say how your design is reset.
- **Parameters.** They keep their default values, and the report lists them.
- **Several clocks.** The solvers treat them as independent.
- **Assertions.** Only immediate assertions are supported. The open-source front end does not read sequences such as `a |-> ##1 b`.
- **Liveness.** "Eventually" cannot be proved. Ask for a number of cycles instead.
- **Timing.** Delays and analogue behaviour are out of reach.
