reg started = 0;
always @(posedge clk) begin
    started <= 1;
    if (!started) assume (rst); // everyone starts on this bank

    // We claim they never all get across.
    if (started) assert (eaten || !(wolf && goat && cabbage));
end
