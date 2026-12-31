void harness(void) {
    INPUT_ARRAY(unsigned char, hand, 4);
    INPUT(int, count);
    INPUT(unsigned char, any);
    BOUND(0 <= count && count <= 4, "A larger hand takes longer to check");

    int before = 0;
    for (int i = 0; i < count; i++) before += hand[i] == any;
    sort(hand, count);

    int after = 0;
    for (int i = 0; i < count; i++) after += hand[i] == any;
    CHECK(before == after, "No card appears or disappears");
    for (int i = 1; i < count; i++) CHECK(hand[i - 1] <= hand[i], "The values ascend");
}
