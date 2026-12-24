int main() {
  toy::Counter counter;
  return !counter(4) || counter(5) || counter.value() != 14 || toy::rotate<uint8_t>(0x81, 1) != 3;
}
