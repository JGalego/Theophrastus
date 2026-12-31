#ifndef RING_BUFFER_H
#define RING_BUFFER_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define RING_CAPACITY 16u

/* A fixed-capacity FIFO of bytes. `count` never exceeds RING_CAPACITY and
 * `head` always indexes a valid slot. */
typedef struct {
    uint8_t slots[RING_CAPACITY];
    size_t head;
    size_t count;
} ring_buffer;

void ring_init(ring_buffer *ring);
bool ring_push(ring_buffer *ring, uint8_t value);
bool ring_pop(ring_buffer *ring, uint8_t *value);

#endif
