#!/usr/bin/env bash
# Reprove and rerun svm-000003 from source. Local only: no network account, key or transaction.
# Needs Lean 4.36.0, Python with requirements-pq.txt, z3-solver and solders 0.29.0, and the pinned
# Solana tools (scripts/pq_registry_gate_tools.py installs them, Linux x86-64).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../.." && pwd)"
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
bin="${CRUST_SOLANA_BIN:-$HOME/.cache/solana/agave-4.4.2/solana-release/bin}"
cd "$here/verifier"
PATH="$bin:$PATH" CARGO_TARGET_DIR="$out/target" "$bin/cargo-build-sbf" --arch v3 --tools-version v1.57 \
  --sbf-out-dir "$out" -- --locked
(cd "$out" && sha256sum -c "$here/verifier/program.so.sha256")
cd "$root"
./crust check "$here/program.crust"
./crust prove "$here/program.crust" --out "$out/receipt.json"
./crust verify "$out/receipt.json"
./crust verify "$here/program.receipt.json"
CRUST_PQ_VERIFIER="$out/crust_pq_verifier.so" python3 -m unittest -v tests.test_pq_registry_gate tests.test_pq_gate_registry_link
