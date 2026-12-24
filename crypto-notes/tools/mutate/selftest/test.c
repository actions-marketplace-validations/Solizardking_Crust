#include <stdint.h>
#include <stddef.h>
int sum(const uint8_t *in, size_t n);
int main(void) {
  uint8_t in[9] = {255, 255, 255, 255, 255, 255, 255, 255, 1};
  return sum(in, 8) != 2040 || sum(in, 1) != 255 || sum(in, 9) != -1;
}
