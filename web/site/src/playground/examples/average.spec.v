always @* begin
    if (first <= second)
        assert (first <= result && result <= second);
    else
        assert (second <= result && result <= first);
end
