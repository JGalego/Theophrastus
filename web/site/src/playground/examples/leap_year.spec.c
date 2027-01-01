void harness(void) {
    INPUT(int, year);
    REQUIRE(1583 <= year && year <= 9999, "The calendar starts after 1582");

    bool calendar = is_leap_year(year);
    bool fast = is_leap_year_fast(year);
    CHECK(fast == calendar, "Both versions agree on every year");
}
