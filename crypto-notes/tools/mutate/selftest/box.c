// A toy: a sum with a length check, a wipe and a barrier.
#include <stdint.h>
#include <string.h>

static uint32_t barrier(uint32_t x) {
  __asm__ volatile("" : "+r"(x));
  return x;
}

int sum(const uint8_t *in, size_t n) {
  uint8_t copy[8];
  uint32_t total = 0;
  if (n > 8) return -1;
  memcpy(copy, in, n);
  for (size_t i = 0; i != n; i++) total += copy[i];
  explicit_bzero(copy, sizeof copy);
  return barrier(total) & 0xfff;
}
