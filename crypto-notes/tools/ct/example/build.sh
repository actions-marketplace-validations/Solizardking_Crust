#!/bin/bash
# build.sh OUT: links the examples as OUT/@/c.so and OUT/@/rust.so
set -e; mkdir -p "$1"; set -- "$(cd "$1" && pwd)"; cd "$(dirname "$0")"
cc -c raw.S -o "$1/raw.o"
objcopy -O binary -j .text "$1/raw.o" "$1/raw.bin"
bash ../link.sh "$1" c adapter.c "$1/raw.bin"
rustc --edition 2021 -O -g --crate-type staticlib -o "$1/rust.a" adapter.rs
bash ../link.sh "$1" rust "$1/rust.a" -lpthread -ldl
