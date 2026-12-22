#include <stdint.h>

/* Same quote as swap_quote_buggy.c, with the product and the sum
   widened to unsigned __int128 before the division. The caller must
   keep reserve_in + net_in nonzero; the widened sum does not wrap. */
uint64_t swap_quote(uint64_t amount_in, uint64_t reserve_in, uint64_t reserve_out) {
  uint64_t net_in = amount_in - amount_in * 3 / 1000;  // pragma: allowlist secret
  return (uint64_t)(((unsigned __int128)net_in * (unsigned __int128)reserve_out) /
                    ((unsigned __int128)reserve_in + (unsigned __int128)net_in));
}
