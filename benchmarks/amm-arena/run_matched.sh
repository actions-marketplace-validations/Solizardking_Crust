#!/usr/bin/env bash
# AMM Arena: portable matched replay of the recorded LiteSVM 0.18.4 five-way receipt.
# Offline synthetic fixtures only: no network, no wallet, no deployment, no real funds.
#
# Rebuilds both pinned runners from the committed sources and lock files, rebuilds the
# optimized Crust ELF from source, checks every pinned input hash, replays all lanes,
# and requires each per-lane receipt to be byte-identical to results/lanes/.
#
# usage: sh benchmarks/amm-arena/run_matched.sh [--out DIR]
#   DIR defaults to a fresh temporary directory. Needs cargo/rustc 1.97.1 with the
#   locked crates already cached (the build runs with --locked --offline), Python 3.10+,
#   and the repository's pinned solders only if you also rerun replay.py.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../.." && pwd)"
out=""
if [ "${1:-}" = "--out" ]; then out="${2:?--out needs a directory}"; fi
if [ -z "$out" ]; then out="$(mktemp -d)"; fi
mkdir -p "$out"
out="$(cd "$out" && pwd)"

toolchain="${ARENA_RUST_TOOLCHAIN:-1.97.1}"
cd "$here"

echo "== pinned inputs"
sha256sum -c results/SHA256SUMS

echo "== oracle expectations regenerate to the pinned corpus-expect.txt"
(cd "$root" && PYTHONPATH=benchmarks/amm-arena python3 - <<'PY' > "$out/corpus-expect.txt"
import oracle
rows = []
for c in oracle.corpus():
    ok = 1 if c["code"] == 0 else 0
    code = "null" if c["code"] == 0 else str(c["code"])
    nums = "null" if c["numbers"] is None else ",".join(str(x) for x in c["numbers"])
    state = ",".join(str(x) for x in c["state"])
    rows.append(f'{c["name"]}|{ok}|{code}|{nums}|{state}')
print("\n".join(rows))
PY
)
cmp "$out/corpus-expect.txt" corpus-expect.txt

echo "== rebuild runners (cargo +$toolchain, --locked --offline)"
(cd runner/raw && cargo "+$toolchain" build --release --locked --offline --quiet)
(cd runner/anchor && cargo "+$toolchain" build --release --locked --offline --quiet)
raw="runner/raw/target/release/arena_litesvm0184"
anchor="runner/anchor/target/release/anchor_litesvm0184"
sha256sum "$raw" "$anchor"

echo "== rebuild the optimized Crust ELF from source"
(cd "$root" && ./crust build native/examples/arena_amm.crust --target sbpf-arena-amm \
  --out "$out/crust_optimized_rebuilt.so" > /dev/null)
cmp "$out/crust_optimized_rebuilt.so" artifacts/crust_optimized_amm.so

echo "== matched replay"
mkdir -p "$out/lanes"
replay() { # runner, label, elf
  "$1" "$2" "$3" corpus-expect.txt "$out/lanes/$2.json"
  if cmp -s "$out/lanes/$2.json" "results/lanes/$2.json"; then
    echo "$2: byte-identical to results/lanes/$2.json"
  else
    echo "$2: DIFFERS from results/lanes/$2.json" >&2
    exit 1
  fi
}
replay "$raw" crust_optimized "$out/crust_optimized_rebuilt.so"
replay "$raw" crust_baseline_646 artifacts/crust_baseline_646_amm.so
replay "$raw" rattle_35110d3c artifacts/rattle_35110d3c_amm.so
replay "$raw" rattle_f3051535 artifacts/rattle_f3051535_amm.so
replay "$raw" pinocchio artifacts/pinocchio_amm.so
replay "$raw" native_rust artifacts/native_amm.so
replay "$anchor" anchor artifacts/anchor_amm.so

echo "== original receipt unchanged"
sha256sum results/matched-5way-litesvm0184-receipt.json
echo "amm-arena matched replay: 7/7 lane receipts byte-identical (6 lanes; Rattle recorded at two commits)"
