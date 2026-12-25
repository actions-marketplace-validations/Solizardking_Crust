/* Splits an amount by a basis-point share and returns both outputs in one value:
   the share in the high 64 bits, the remainder in the low 64 bits.
   The share is rounded down. Above 10000 basis points it is the whole amount. */
#include <stdint.h>

unsigned __int128 fee_split(uint64_t amount, uint64_t bps) {
    if (bps > 10000u) {
        return (unsigned __int128)amount << 64;
    }
    uint64_t share = (uint64_t)((unsigned __int128)amount * bps / 10000u);
    uint64_t rest = amount - share;
    return ((unsigned __int128)share << 64) | rest;
}
