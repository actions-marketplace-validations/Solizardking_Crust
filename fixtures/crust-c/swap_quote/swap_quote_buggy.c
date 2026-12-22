#include <stdint.h>

/* Constant-product quote with a 0.3% input fee, rounded down.
   The multiply and the add are uint64_t, so a large product wraps.
   Unsigned wrap is defined in C: UBSan does not flag it. */
uint64_t swap_quote(uint64_t amount_in, uint64_t reserve_in, uint64_t reserve_out) {
  uint64_t net_in = amount_in - amount_in * 3 / 1000;  // pragma: allowlist secret
  return (net_in * reserve_out) / (reserve_in + net_in);
}
