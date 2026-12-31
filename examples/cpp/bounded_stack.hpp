#pragma once

#include <cstddef>

// A fixed-capacity LIFO of integers.
class BoundedStack {
public:
    static constexpr std::size_t kCapacity = 4;

    // Returns false and leaves the stack unchanged when full.
    bool push(int value);
    // Removes the newest element into `value`. Returns false when empty.
    bool pop(int &value);
    std::size_t size() const { return size_; }

private:
    int values_[kCapacity] = {};
    std::size_t size_ = 0;
};
