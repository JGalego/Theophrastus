reg started = 0;
always @(posedge clk) begin
    started <= 1;
    if (!started) assume (rst); // starts with the main road

    // Never both at once.
    if (started) assert (!(main_green && side_green));
end
