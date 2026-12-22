/* Capped accounting debit: returns the balance after the call.
   An amount above the balance is refused and the balance is returned unchanged. */
#include <stdint.h>

uint64_t capped_debit(uint64_t balance, uint64_t amount) {
    if (amount > balance) {
        return balance;
    }
    return balance - amount;
}
