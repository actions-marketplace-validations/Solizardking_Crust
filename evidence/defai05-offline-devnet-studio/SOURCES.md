# Sources and project policy

The implementation uses only the following public project and protocol references. All network-specific values are labelled as documentation references, not as live observations.

1. [Crust DEFAI-05 Issue #815](https://github.com/Solizardking/Crust/issues/815) — approved offline UI and unsigned planning scope, bounty conditions and requested evidence.
2. [Crust repository](https://github.com/Solizardking/Crust) — language, compiler and proof tooling. Submission branch base used: `c757835cad1e904a6b2e1c1351da09e95992613b`.
3. [Solana clusters](https://solana.com/docs/references/clusters) — cluster descriptions and Devnet limitations/reset caveat.
4. [Solana `getGenesisHash` RPC reference](https://solana.com/docs/rpc/http/getgenesishash) — the Base58 Genesis Hash displayed in this example is copied from the documentation example response; this project did not query a live RPC endpoint.
5. [Solana built-in programs](https://solana.com/docs/core/programs/builtin-programs) — Stake Program ID reference.
6. [Solana Stake Program repository](https://github.com/solana-program/stake/blob/main/README.md) — official Stake Program account address and client/source reference.

## License and repository boundaries

The deliverable is located under `evidence/defai05-offline-devnet-studio/`. A narrowly scoped REUSE override explicitly attributes this contribution to `wondxpt` under Apache-2.0, in line with `CONTRIBUTING.md` (contributors retain their copyright). No files in proprietary `studio/**` paths are modified. No upstream source is copied into this package except references to the project's own Crust CLI and verifier used by the reproduction commands.

## Evidence interpretation

- The genesis hash and Stake Program ID are static references; their use in this local model does not establish a current on-chain state.
- The fee fixture is synthetic. It must not be cited as a current Solana fee.
- The compiler receipt demonstrates only the stated Crust model properties for this source and toolchain.
- The screenshot is a browser-rendered initial-state view. UI flow behavior is tested with the dependency-free Node harness in `test/browser-flow.test.cjs`.
