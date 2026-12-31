void harness() {
    INPUT(Account, first);
    INPUT(Account, second);
    INPUT(unsigned, amount);
    INPUT(bool, same);
    REQUIRE(first.balance <= 1000000 && second.balance <= 1000000, "The bank limits every account");
    unsigned before = first.balance + second.balance;

    if (same) {
        transfer(first, first, amount);
    } else {
        transfer(first, second, amount);
    }
    CHECK(first.balance + second.balance == before, "Money is neither made nor lost");
}
