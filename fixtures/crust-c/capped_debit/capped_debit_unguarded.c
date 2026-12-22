/* Wrong on purpose: no overdraft check, so the balance wraps. */
#include <stdint.h>

uint64_t capped_debit(uint64_t balance, uint64_t amount) {
    return balance - amount;
}
