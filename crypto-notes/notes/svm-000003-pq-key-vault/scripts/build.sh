#!/usr/bin/env bash
# Build the vault for one verifier program id, and run every test against both ELFs.
#   PQ_VERIFIER_ID=<id> FNDSA_VERIFIER_SO=/path/fndsa512_verify.so scripts/build.sh [OUT_DIR]
# Needs cargo-build-sbf 4.6.0. No network access to Solana, no keys.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${PQ_VERIFIER_ID:?the program id the FN-DSA verifier is, or will be, deployed at}"
: "${FNDSA_VERIFIER_SO:?the verifier ELF built from lean-svm f55fdf8}"
FNDSA_VERIFIER_SO="$(cd "$(dirname "$FNDSA_VERIFIER_SO")" && pwd)/$(basename "$FNDSA_VERIFIER_SO")"
out="${1:-target/deploy}"; mkdir -p "$out"; out="$(cd "$out" && pwd)"
want=8f1ed507b61d8862ef663387679813de9913bc1cf8d9dcf2a52db9e225ea6ad1
python3 - "$FNDSA_VERIFIER_SO" "$want" <<'PY'
import hashlib, sys
got = hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest()
sys.exit(None if got == sys.argv[2] else f"verifier ELF is {got}, not the certified {sys.argv[2]}")
PY
export PQ_VERIFIER_ID FNDSA_VERIFIER_SO VAULT_SO="$out/pq_key_vault.so"
cargo-build-sbf --arch v3 --manifest-path program/Cargo.toml --sbf-out-dir "$out" -- --locked
rm -f "$out/pq_key_vault-keypair.json"   # cargo-build-sbf makes a throwaway key; never deploy with it
cargo test --locked -- --nocapture
python3 - "$VAULT_SO" <<'PY'
import hashlib, struct, sys
d = open(sys.argv[1], "rb").read()
assert struct.unpack("<I", d[48:52])[0] == 3, "mainnet deploys need sBPF v3"
print(f"{sys.argv[1]}\n  {len(d)} bytes, sBPF v3, SHA-256 {hashlib.sha256(d).hexdigest()}")
PY
