// A drink costs three coins.
// Pressing refund returns the coins that are left.
module vending_machine (
    input  wire       clk,
    input  wire       rst,
    input  wire       coin,
    input  wire       buy,
    input  wire       refund,
    output reg  [2:0] credit,
    output reg        drink,
    output reg  [2:0] returned
);
    always @(posedge clk) begin
        drink    <= 0;
        returned <= 0;
        if (rst) begin
            credit <= 0;
        end else begin
            if (buy && credit >= 3) begin
                drink  <= 1;
                credit <= credit - 3;
            end else if (coin && credit < 7)
                credit <= credit + 1;
            if (refund) begin
                returned <= credit;
                credit   <= 0;
            end
        end
    end
endmodule
