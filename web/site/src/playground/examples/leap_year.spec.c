void harness(void) {
    INPUT(int, year);
    REQUIRE(1583 <= year && year <= 9999, "The calendar starts after 1582");

    CHECK(is_leap_year_fast(year) == is_leap_year(year), "Both versions agree on every year");
}
