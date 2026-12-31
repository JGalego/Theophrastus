/// Returns what a buyer pays for `shares` of an offer, in cents.
/// The price is quoted for 100 shares, as in many order books.
pub fn cost(shares: u32, price: u32) -> u64 {
    u64::from(shares) * u64::from(price) / 100
}
