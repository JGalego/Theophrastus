// Narrows down where a key is in a sorted table.
// The key is always between low and high.
module binary_search (
    input  wire       clk,
    input  wire       rst,
    input  wire       greater, // than the entry at middle
    output reg  [3:0] low,
    output reg  [3:0] high,
    output wire [3:0] middle
);
    assign middle = (low + high) >> 1;

    always @(posedge clk) begin
        if (rst) begin
            low  <= 0;
            high <= 15;
        end else if (low < high) begin
            if (greater) low <= middle + 1;
            else         high <= middle;
        end
    end
endmodule
