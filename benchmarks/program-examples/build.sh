#!/usr/bin/env bash
# Build the rivals: benchmarks/program-examples/build.sh OUT_DIR
# Needs Linux x86-64, scripts/pq_registry_gate_tools.py, and for the assembly version `cargo install sbpf --version 0.4.0`.
set -euo pipefail
out="$(mkdir -p "$1" && cd "$1" && pwd)"
bin="${CRUST_SOLANA_BIN:-$HOME/.cache/solana/agave-4.4.2/solana-release/bin}"
export PATH="$bin:$PATH" CARGO_TARGET_DIR="$out/target"
git clone -q https://github.com/solana-developers/program-examples "$out/src"
cd "$out/src"
git checkout -q 5848801eaa95a325ea8950054644a2d25eb2064b
build() { # folder, output, cargo arguments
  (cd "basics/$1" && cargo-build-sbf --arch v3 --tools-version v1.57 --sbf-out-dir "$out/$2" -- "${@:3}")
}
quiet=(--features no-log-ix-name)
build counter/native/program c-native
build counter/pinocchio/program c-pino
build counter/anchor/programs/counter_anchor c-anchor
build counter/anchor/programs/counter_anchor c-anchor-nolog "${quiet[@]}"
build transfer-sol/native/program t-native
build transfer-sol/pinocchio/program t-pino
build transfer-sol/anchor/programs/transfer-sol t-anchor
build transfer-sol/anchor/programs/transfer-sol t-anchor-nolog "${quiet[@]}"
# The same counters without their log lines.
sed -i '/^ *msg!(/d' basics/counter/native/program/src/lib.rs
sed -i '/^ *log!(/d; /pinocchio_log/d' basics/counter/pinocchio/program/src/lib.rs
build counter/native/program c-native-nolog
build counter/pinocchio/program c-pino-nolog
if command -v sbpf > /dev/null; then
  (cd basics/transfer-sol/asm && sbpf build && mkdir -p "$out/t-asm" && find . "$out/target" -name 'transfer-sol-cpi.so' -exec cp {} "$out/t-asm/" \;)
fi
