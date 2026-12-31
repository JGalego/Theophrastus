#include <stdlib.h>

void harness(void) {
    INPUT(size_t, received);
    INPUT(size_t, space);
    REQUIRE(0 < received && received <= 16384, "A TLS record holds at most 16 KB");
    REQUIRE(2 + 65535 <= space && space <= 100000, "The response has room for any length");
    unsigned char *request = malloc(received);
    unsigned char *response = malloc(space);
    REQUIRE(request && response, "There is enough memory");

    size_t sent = heartbeat(request, received, response);
    CHECK(sent <= received, "The response is never longer than the request");
}
