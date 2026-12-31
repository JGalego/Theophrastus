/// A rate limiter holding at most `capacity` tokens.
pub struct TokenBucket {
    capacity: u32,
    tokens: u32,
}

impl TokenBucket {
    /// Creates a full bucket.
    pub fn new(capacity: u32) -> Self {
        Self { capacity, tokens: capacity }
    }

    /// Adds `amount` tokens, never exceeding the capacity.
    pub fn refill(&mut self, amount: u32) {
        self.tokens = self.tokens.saturating_add(amount).min(self.capacity);
    }

    /// Takes `amount` tokens and returns true, or returns false and takes none.
    pub fn take(&mut self, amount: u32) -> bool {
        if amount > self.tokens {
            return false;
        }
        self.tokens -= amount;
        true
    }

    pub fn available(&self) -> u32 {
        self.tokens
    }
}
