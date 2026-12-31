// The average of two numbers lies between them.
module average (
    input  wire [7:0] first,
    input  wire [7:0] second,
    output wire [7:0] result
);
    assign result = (first + second) >> 1;
endmodule
