#!/usr/bin/env bash
# Rebuild the verifier and the Rust comparison, then replay everything. Local only: no key, no transaction.
# Needs Linux x86-64, scripts/pq_registry_gate_tools.py, requirements-pq.txt, z3-solver and solders 0.29.0.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../.." && pwd)"
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
bin="${CRUST_SOLANA_BIN:-$HOME/.cache/solana/agave-4.4.2/solana-release/bin}"
build() { # folder, output, cargo arguments
  (cd "$here/$1" && PATH="$bin:$PATH" CARGO_TARGET_DIR="$out/target-$1" "$bin/cargo-build-sbf" --arch v3 \
    --tools-version v1.57 --sbf-out-dir "$out/$2" -- --locked "${@:3}")
}
build pq-verifier verifier
(cd "$out/verifier" && sha256sum -c "$here/pq-verifier/program.so.sha256")
build pq-verifier verifier-devnet --no-default-features --features devnet
build rust plain
build rust tuned --features tuned-division
(cd "$out" && sha256sum -c "$here/rust/program.so.sha256")
cd "$root"
python3 -m native.launchpad_replay --cases 20000 --rust "$out/plain/launchpad_rust.so" \
  --rust-tuned "$out/tuned/launchpad_rust.so" --out "$out/replay.json" > /dev/null
cmp "$out/replay.json" "$here/results/replay.json"
# Beat this curve: Crust beside the best entry so far, which needs only Python to build.
python3 "$here/entries/0sumTX-round2/build.py" --out "$out/entry.so" > /dev/null
python3 -m native.launchpad_replay --cases 20000 --rust "$out/entry.so" --out "$out/round-3.json" > /dev/null
cmp "$out/round-3.json" "$here/results/round-3.json"
python3 scripts/launchpad_page.py && python3 scripts/competition_page.py --check
python3 -m native.launchpad_walk --verifier "$out/verifier/crust_launch_verifier.so" --out "$out/walk.json" > /dev/null
cmp "$out/walk.json" "$here/results/walk.json"
python3 -m native.launchpad_devnet --verifier "$out/verifier-devnet/crust_launch_verifier.so" --out-dir "$out/devnet" > /dev/null
cmp "$out/devnet/rehearsal.json" "$here/results/devnet-rehearsal.json"
CRUST_DEVNET_VERIFIER="$out/verifier-devnet/crust_launch_verifier.so" python3 -m unittest -q tests.test_launchpad_devnet
[[ "${1:-}" == "--no-proof" ]] || ./crust program "$here/launchpad.crust" --optimize --jobs "$(nproc)" --out-dir "$out/proof"
echo "launchpad: everything reproduced"
