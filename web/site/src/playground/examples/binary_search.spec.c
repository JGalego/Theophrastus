void harness(void) {
    INPUT(int, low);
    INPUT(int, high);
    REQUIRE(0 <= low && low <= high, "The search still has a range");

    int position = middle(low, high);
    CHECK(low <= position && position <= high, "The search never leaves its range");
}
