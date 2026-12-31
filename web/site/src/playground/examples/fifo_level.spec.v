reg started = 0;
always @(posedge clk) begin
    started <= 1;
    if (!started) assume (rst); // starts empty

    // The FIFO holds eight entries.
    if (started) assert (level <= 8);
end
