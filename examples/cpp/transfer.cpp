#include <cstdint>

struct Account {
    std::uint32_t balance;
};

// Moves money between two accounts. Returns false if there is not enough.
bool transfer(Account &from, Account &to, std::uint32_t amount) {
    if (amount > from.balance) {
        return false;
    }
    std::uint32_t remaining = from.balance - amount;
    std::uint32_t increased = to.balance + amount;
    from.balance = remaining;
    to.balance = increased;
    return true;
}
