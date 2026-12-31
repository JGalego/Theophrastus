/* Returns an index of `key` in the ascending array `values`, or -1. */
int binary_search(const int *values, int length, int key) {
    int low = 0;
    int high = length - 1;
    while (low <= high) {
        int middle = low + (high - low) / 2;
        if (values[middle] == key) {
            return middle;
        }
        if (values[middle] < key) {
            low = middle + 1;
        } else {
            high = middle - 1;
        }
    }
    return -1;
}
