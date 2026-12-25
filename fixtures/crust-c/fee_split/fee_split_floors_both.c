/* Wrong on purpose: the remainder is rounded down as well, so a unit is lost. */
#include <stdint.h>

unsigned __int128 fee_split(uint64_t amount, uint64_t bps) {
    if (bps > 10000u) {
        return (unsigned __int128)amount << 64;
    }
    uint64_t share = (uint64_t)((unsigned __int128)amount * bps / 10000u);
    uint64_t rest = (uint64_t)((unsigned __int128)amount * (10000u - bps) / 10000u);
    return ((unsigned __int128)share << 64) | rest;
}
