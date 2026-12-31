// Occupancy counter for a FIFO holding up to eight entries.
//
// Deliberate defect: a write is accepted while the FIFO is full.
module fifo_level (
    input  wire       clk,
    input  wire       rst,
    input  wire       write,
    input  wire       read,
    output reg  [3:0] level,
    output wire       full,
    output wire       empty
);
    assign full  = level == 4'd8;
    assign empty = level == 4'd0;

    always @(posedge clk) begin
        if (rst)
            level <= 4'd0;
        else if (write && !(read && !empty))
            level <= level + 4'd1;
        else if (read && !write && !empty)
            level <= level - 4'd1;
    end
endmodule
