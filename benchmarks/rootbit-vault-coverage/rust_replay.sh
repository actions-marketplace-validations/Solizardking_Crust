#!/usr/bin/env bash
# Start at the scratch root (parent of lab/).
set -euo pipefail
export LC_ALL=C
test "$(git -C rootbit rev-parse HEAD)" = e582f7d8cfd868076718add547b241a0d04b6fce
test "$(git -C upstream rev-parse HEAD)" = d9db05979dbe443e50ad96aaa45c0f5a1b36365a
(cd rootbit && python3 rootbit.py --compact-errors compare/full.root -o ../rootbit.so)
(cd rootbit && python3 compare/full.py ../upstream > ../full.csv)
(cd lab && python3 integrate.py)
cargo +1.100.1 build --release --locked --manifest-path rootbit/suite/harness/Cargo.toml --bin decisions
exe=$(realpath "${CARGO_TARGET_DIR:-rootbit/suite/harness/target}/release/decisions")
work=$(mktemp -d)
for name in rootbit hybrid; do
    mkdir -p "$work/$name/bin/rootbit"
    cp full.csv "$work/$name/full.csv"
    cp "$name.so" "$work/$name/bin/rootbit/full.so"
    (cd "$work/$name" && "$exe" --full rootbit) > "$work/$name.csv"
done
python3 lab/score_rust.py "$work/rootbit.csv" "$work/hybrid.csv" full.csv rootbit.so hybrid.so > rust-receipt.json
printf 'Raw CSVs: %s\n' "$work"
