# Crust on Solana EdgeNet: engineering roadmap

Crust is an **independent** Solana-first language. EdgeNet is a target,
not an endorsement. Crust has not been adopted as an official Solana
language.

| Stage | Evidence required |
|---|---|
| Native Solana baseline | Reproducible sBPF from Crust source, pinned account/instruction layout, success and rejection replay; separate local compute receipts. |
| Developer SDK | Generate typed instruction bytes and ordered account metas from one versioned ABI. No implicit signing, key handling, or broadcast. Test against the same native ELF. |
| EdgeNet read-only compatibility | Pin genesis/cluster identity and tool versions, test serialization parity, and fail closed on reset or mismatch. A genesis match is not a transaction or feature proof. |
| PQ integration | Keep offline, library-backed ML-DSA-44 attestations distinct from network authorization. Verify exact supported formats and published test vectors. Bind chain, request and key epoch and reject downgrade. Never infer PQ protection from a legacy transaction or a receipt label. |
| EdgeNet rehearsal | With explicit approval, use disposable test identities, verify current network capabilities, capture a confirmed receipt and exact artifact hash, and document the assumptions. Never use production keys or funds. |
| Adoption | Publish a reproducible conformance packet, request independent review, and propose integration through the relevant maintainers. Describe endorsements only after they exist. |

See [benchmarks and replay](../benchmarks/README.md). The existing PDA/CPI
probe is a narrow fixture. Native CTC1 transfer and supply are not a
deployed token program, and this roadmap makes no mainnet claim.

## Release gate and path to adoption

The offline gate packages evidence without promoting one kind into another:
```sh
python3 -m pip install --only-binary=:all: -r native/requirements-replay.txt -r requirements-pq.txt
out=$(mktemp -d)
CRUST_LEAN="$(ELAN_TOOLCHAIN=leanprover/lean4:v4.36.0 elan which lean)" \
  python3 -m native.solana_readiness --out "$out/evidence"
```
The gate compiles ordinary Crust wide arithmetic twice, runs the native
LiteSVM fixture tests, checks the exact Wallet cap block of the separate
finance ELF in Lean, and exercises the existing detached PQ implementation.
It writes source/ELF hashes and log hashes only when the checks pass. The
source-driven wide binary is **not** the Wallet proof subject.

1. **One program a developer can modify.** Replace fixed lowerings gradually.
   Start with typed zero-copy accounts, PDA/CPI and an emitted ABI/client for
   a counter or authorization-free test example. Verify generated ABI bytes
   against Solana Kit. Match stock Agave on the exact emitted ELF, and
   publish assumptions and rejection behavior separately.
2. **An EdgeNet-only interoperability lane.** Verify the current pinned
   genesis and advertised capabilities. Reproduce TxV2 bytes against
   official SDK fixtures and read back one independently confirmed
   disposable test transaction before describing native support.
   Test wrong cluster, wrong context, stale epoch and downgrade failures.
   Detached ML-DSA-44 is publisher evidence, not chain authorization.
   See the [Solana signing roadmap](https://solana.com/upgrades/post-quantum-transaction-signing)
   and [FIPS 204](https://csrc.nist.gov/pubs/fips/204/final); a roadmap date
   or approved SIMD is not proof a feature is activated on a cluster.
3. **PQAI without putting training on chain.** Replay Crust Alpha training
   off-chain. Publish a synthetic model, pinned recipe, ordered checkpoint
   receipts and separate publisher attestation on OnChainAI.fund.
   Bind the model digest, training manifest and epoch; don't treat a
   signature as a proof of training or a chain commitment as a PQ upgrade.
4. **External adoption.** Ship versioned packages and a ten-minute guide,
   define a contribution-friendly policy for the SDK, examples and ABI
   while preserving rights to the compiler, and get two independent teams to
   reproduce builds and runtime results. Request an ecosystem integration
   only after making that packet usable. A SIMD is appropriate for a
   protocol change, not for selecting a language targeting existing sBPF.

There is no Solana endorsement, mainnet rollout, PQ transaction signing
or broadcast in this gate.
