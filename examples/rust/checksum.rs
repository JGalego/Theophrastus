/// Returns the sum of `bytes` modulo 256.
///
/// Deliberate defect: the running sum overflows for ordinary inputs.
pub fn checksum(bytes: &[u8]) -> u8 {
    let mut sum: u8 = 0;
    for byte in bytes {
        sum += byte;
    }
    sum
}
