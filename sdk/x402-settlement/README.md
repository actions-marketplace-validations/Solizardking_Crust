# x402 settlement ABI and generated clients

Fixture ABI and callers for the model-level x402 A2A settlement spec.
See [docs/x402-settlement.md](../../docs/x402-settlement.md).

| Path | Contents |
| --- | --- |
| `abi.json` | `crust/anchor-abi/v1` recovered from `fixtures/anchor/x402_settlement.idl.json` |
| `x402_settlement.idl.json` | Anchor 0.30+ IDL |
| `x402_settlement.codama.json` | Codama `rootNode` |
| `clients/` | `crust client-gen` output: Rust, `no_std` CPI, TypeScript |

The program address is the system-program placeholder. These files do not
deploy a program, sign, or settle a payment.
