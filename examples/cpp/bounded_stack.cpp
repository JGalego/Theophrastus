#include "bounded_stack.hpp"

// Deliberate defect: the guard admits one element too many.
bool BoundedStack::push(int value) {
    if (size_ > kCapacity) {
        return false;
    }
    values_[size_++] = value;
    return true;
}

bool BoundedStack::pop(int &value) {
    if (size_ == 0) {
        return false;
    }
    value = values_[--size_];
    return true;
}
