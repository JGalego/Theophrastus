reg started = 0;
always @(posedge clk) begin
    started <= 1;
    if (!started) assume (rst); // starts empty

    // Nobody gets a drink and a refund at once.
    if (started) assert (!drink || returned == 0);
end
