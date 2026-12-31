#include "ring_buffer.h"

void ring_init(ring_buffer *ring) {
    ring->head = 0;
    ring->count = 0;
}

/* Appends `value`. Returns false and leaves the buffer unchanged when full. */
bool ring_push(ring_buffer *ring, uint8_t value) {
    if (ring->count == RING_CAPACITY) {
        return false;
    }
    ring->slots[(ring->head + ring->count) % RING_CAPACITY] = value;
    ring->count++;
    return true;
}

/* Removes the oldest byte into `value`. Returns false when empty. */
bool ring_pop(ring_buffer *ring, uint8_t *value) {
    if (ring->count == 0) {
        return false;
    }
    *value = ring->slots[ring->head];
    ring->head = (ring->head + 1) % RING_CAPACITY;
    ring->count--;
    return true;
}
