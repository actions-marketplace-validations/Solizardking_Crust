/* Wrong on purpose: >= also refuses a debit of the exact balance. */
#include <stdint.h>

uint64_t capped_debit(uint64_t balance, uint64_t amount) {
    if (amount >= balance) {
        return balance;
    }
    return balance - amount;
}
