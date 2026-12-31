fn harness() {
    let shares: u32 = kani::any();
    let price: u32 = kani::any();
    require!(shares > 0 && price > 0, "The order book rejects empty offers");

    check!(cost(shares, price) > 0, "Nobody gets shares for free");
}
