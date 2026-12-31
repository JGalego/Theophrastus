/// Returns the index of a largest element of a non-empty slice.
pub fn max_index(values: &[u64]) -> usize {
    let mut best = 0;
    let mut index = 1;
    while index < values.len() {
        if values[index] > values[best] {
            best = index;
        }
        index += 1;
    }
    best
}
