// A toy: a template, a class in a namespace and an operator.
#include <cstdint>

namespace toy {
template <typename T> T rotate(T x, unsigned n) { return x << n | x >> (8 * sizeof(T) - n); }

class Counter {
  uint8_t count = 3;

public:
  bool operator()(uint8_t step) {
    if (step > 4) return false;
    count += step;
    return true;
  }
  uint8_t value() const { return rotate<uint8_t>(count, 1); }
};
}

#include "test.cpp"
