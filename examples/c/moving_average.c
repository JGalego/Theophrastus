/* Returns the average of two readings. The result lies between them.
 *
 * Deliberate defect: the sum overflows for large readings. */
int average(int first, int second) {
    return (first + second) / 2;
}
