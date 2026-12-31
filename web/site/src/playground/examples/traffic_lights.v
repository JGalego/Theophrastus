// The main road has green until a car waits on the side road.
// An ambulance gets green on the main road at any time.
module traffic_lights (
    input  wire clk,
    input  wire rst,
    input  wire car,
    input  wire ambulance,
    output reg  main_green,
    output reg  side_green
);
    always @(posedge clk) begin
        if (rst) begin
            main_green <= 1;
            side_green <= 0;
        end else if (ambulance) begin
            main_green <= 1;
            side_green <= 0;
        end else begin
            main_green <= !car;
            side_green <= car;
        end
    end
endmodule
