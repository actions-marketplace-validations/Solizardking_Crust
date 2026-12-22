# Anton exact-byte model certificate

This is the next offline gate after the Anton accounting canary in #37.
The original source and exact 384-byte image are pinned. The independently
written 33-instruction table drives both a Lean byte encoder and a bounded
instruction execution model. A certificate request embeds the actual image
bytes; Lean must check their equality with the model's canonical ELF and
check the modeled acceptance relation against AntonTrade.

Only the original argument order and source bytes are admitted, not the
compiler's other legal permutations. The Python request has no compiler
import, and hash recognition is not a kernel result.

The developer's local LiteSVM receipt reported 782/782 matches (130
accepts, 652 rejects) for SHA-256
`60d801d42861d411efcea01271786a8a6ec5a2961f443ebe66532edea31e62fb`.
The supplied Lean output checked the abstract accounting theorems. These
are reported local results, not a new independently authenticated CI replay.
The runtime script's `kernel_checked: false` remains correct.

## Run locally

From the repository root, using the existing runtime virtual environment
and pinned Lean 4.36.0:

```sh
dir=$(mktemp -d)
python -m unittest -v tests.test_native_anton tests.test_anton_certificate
python -m crustcli compile native/examples/anton_trade.crust \
  --target sbpf-anton --out "$dir/anton-trade.so"
python -m native.anton_replay "$dir/anton-trade.so"
CRUST_LEAN="$(command -v lean)" bash native/check_anton_certificate.sh \
  native/examples/anton_trade.crust "$dir/anton-trade.so" "$dir/certificate"
cat "$dir/certificate/kernel-evidence.json"
```

The final JSON is written only if all three Lean checks succeed, the
generated source hash matches, and expected axiom reports contain no axioms
outside the standard allowlist (propext, Classical.choice, Quot.sound). Any
error or missing checker stops before a successful kernel record. The
checker script installs nothing, makes no RPC calls, and uses no wallet.

The model assumes already decoded accessible u64 words at fixed ABI offsets;
it does not prove finite-buffer reads, a Solana loader, a complete sBPF ISA,
memory safety of an arbitrary program, Crust parser/compiler correctness,
or independent runtime correctness. It proves modeled acceptance, not
native custody, agent membership, nonce consumption or settlement; no funds
or on-chain state are touched. Independent runtime replay remains separate.
Do not deploy or describe the candidate as a full vault or verified runtime.

The workflow repair changes only YAML scalar formatting in the install
command; it does not alter the pinned runtime dependency.
