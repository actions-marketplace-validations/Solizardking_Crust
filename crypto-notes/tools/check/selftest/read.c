// Reads one byte too far if it is given an argument, or the input "bug!".
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

static int last(size_t beyond) {
  volatile char *p = calloc(4, 1);
  int value = p[3 + beyond];
  free((void *)p);
  return value;
}

#ifdef FUZZ
int LLVMFuzzerTestOneInput(const uint8_t *data, size_t n) { return last(FUZZ && n >= 4 && !memcmp(data, "bug!", 4)) & 0; }
#else
int main(int argc, char **argv) { return last(argc > 1); }
#endif
