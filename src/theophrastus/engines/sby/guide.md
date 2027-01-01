# Writing a SymbiYosys specification

Write Verilog statements without a surrounding module. They are inserted before `endmodule` of the target, so they can read every port, wire and register of the design. They may only drive signals that they declare themselves.

## Vocabulary

- `assert (condition);` inside `always @(posedge clk)` states what must hold in every reachable clock cycle.
- `assume (condition); // reason` states what the environment guarantees. It must mention an input of the module, because assuming something about the design would hide its defects.
- `$past(signal)`, `$rose(signal)`, `$fell(signal)`, `$stable(signal)`, `$onehot(signal)` and `$countones(signal)` relate values within and across cycles.
- `(* anyconst *) reg [7:0] name;` declares a constant with an arbitrary value, for example to follow one address of a memory.

## Rules

- Registers without an initial value start with an arbitrary value. Track the first cycle and assume reset there, as in the example.
- Guard every use of `$past` so that it is not evaluated in the first cycle.
- Write immediate assertions as shown. Sequences such as `a |-> ##1 b` are not supported by the open-source front end. Use `if ($past(a)) assert (b);` instead.
- Use names the design does not use.
- Macros and directives, such as `` `define ``, `` `include `` and `` `ifdef ``, are rejected. So is `restrict`. State an assumption with `assume`, where the report can show it.
- The statements must be valid Verilog and stay inside the module. Do not write `endmodule`.
- Start with `// depth: 40` on its own line if a check only becomes reachable after more than 20 cycles.

## Example

```verilog
reg started = 0;
always @(posedge clk) begin
    started <= 1;
    if (!started) assume (rst); // the design starts in reset
    if (started) assert (level <= 8);
    if (started && !$past(rst) && $past(full)) assert (level <= $past(level));
end
```
