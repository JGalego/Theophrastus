reg started = 0;
always @(posedge clk) begin
    started <= 1;
    if (!started) assume (rst); // starts with the whole table

    // The search never leaves its range.
    if (started) assert (low <= middle && middle <= high);
end
