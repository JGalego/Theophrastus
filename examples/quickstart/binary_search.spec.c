// unwind: 33
#include <stdlib.h>

void harness(void) {
    INPUT(int, length);
    INPUT(int, key);
    REQUIRE(0 <= length, "the length is not negative");
    int *values = malloc(length * sizeof(int));
    REQUIRE(values != NULL, "the array exists");
    int found = binary_search(values, length, key);
    CHECK(-1 <= found && found < length, "a result is an index or -1");
}
