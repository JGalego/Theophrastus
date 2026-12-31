#include <stddef.h>
#include <string.h>

/* Answers a heartbeat, which keeps a secure connection alive. The first two bytes of the
 * request say how many bytes follow. The response sends them back. */
size_t heartbeat(const unsigned char *request, size_t received, unsigned char *response) {
    if (received < 2) {
        return 0;
    }
    size_t length = 2 + (request[0] << 8 | request[1]);
    memcpy(response, request, length);
    return length;
}
