// A farmer rows a wolf, a goat and a cabbage across a river.
// The boat holds one of them at a time. Without the farmer,
// the wolf eats the goat and the goat eats the cabbage.
module river_crossing (
    input  wire       clk,
    input  wire       rst,
    input  wire [1:0] cargo,
    output reg        farmer,
    output reg        wolf,
    output reg        goat,
    output reg        cabbage,
    output reg        eaten
);
    always @(posedge clk) begin
        farmer <= !farmer;
        if (cargo == 1 && wolf == farmer)
            wolf <= !wolf;
        if (cargo == 2 && goat == farmer)
            goat <= !goat;
        if (cargo == 3 && cabbage == farmer)
            cabbage <= !cabbage;

        if (goat != farmer && goat == wolf)
            eaten <= 1;
        if (goat != farmer && goat == cabbage)
            eaten <= 1;

        if (rst)
            {farmer, wolf, goat, cabbage, eaten} <= 0;
    end
endmodule
