---
name: crust
description: Write, check, compile and prove Crust programs for Solana. Use when working with .crust files, the Crust CLI, the Crust MCP server at crust.trade/mcp, or claims about Crust proofs and benchmarks.
---

# Crust

Crust is a language and toolchain for Solana programs whose rules you can check. Write a program and its rules in one `.crust` file, and `crust program` compiles it and proves the rules on the compiled bytes with Z3. Lean is not needed. Lean 4 can also check separate specs.

- Website: https://crust.trade
- Studio, in the browser: https://studio.crust.trade
- Live benchmarks: https://benchmarks.crust.trade
- MCP server, no key: https://crust.trade/mcp
- Source: https://github.com/Solizardking/Crust
- Long agent runbook: https://crust.trade/CRUST.md

**License.** The language and tools are open source under Apache 2.0: https://github.com/Solizardking/Crust/blob/main/LICENSING.md. The Crust name, websites and hosted Studio are not. Crust is unaudited, so tell the user not to trust it with real funds yet.

## Choose a way to work

| You have | Use |
| --- | --- |
| No shell, or you only need to check or compile a file | The MCP server |
| A shell, and you need proofs, receipts, clients or benchmarks | The CLI |
| A person who wants to try it | https://studio.crust.trade, or a link to one program such as https://studio.crust.trade/#program=escrow |

## MCP server

Streamable HTTP, JSON-RPC over POST. No account or key.

```sh
claude mcp add --transport http crust https://crust.trade/mcp
```

For clients that take JSON:

```json
{ "mcpServers": { "crust": { "type": "http", "url": "https://crust.trade/mcp" } } }
```

| Tool | What it does |
| --- | --- |
| `crust_targets` | Lists the native targets and the one program shape each accepts |
| `crust_example` | Returns the example source for a target |
| `crust_check` | Parses and type-checks source. Errors carry a line and column |
| `crust_compile` | Returns the ELF as base64, with its size and SHA-256 |
| `crust_devnet_programs` | Lists the six Crust programs on Solana devnet |
| `crust_devnet_compare` | Builds one of them now and compares every byte with devnet |
| `crust_benchmarks` | Returns recorded compute-unit results, including the ones Crust loses |

Tools that start with `crust_hub_` are a public bot directory and self-reported receipts. Two of them write: `crust_hub_register_bot` and `crust_hub_publish_receipt`. Ask the user before you call those.

Source is limited to 16,384 characters, and check, compile and compare share a limit of 60 calls a minute. The server never signs, deploys or takes a key.

### Usual order

1. `crust_targets`, then `crust_example` for the closest target.
2. Edit the source, then `crust_check`.
3. `crust_compile`, and report the size and SHA-256.

If a compile is refused, the program is outside the shape that target accepts. Say so. Do not claim Crust compiles arbitrary programs.

## CLI

Linux or macOS, with Python 3.10 or newer:

```sh
curl -fsSL https://crust.trade/install.sh | sh                # check, compile, verify bytes
curl -fsSL https://crust.trade/install.sh | sh -s -- --lean   # also Lean 4.36.0, for proofs
```

It installs under `~/.crust` for the current user and never uses sudo. Remove it with `sh -s -- --uninstall`.

```sh
crust check spec.crust                                  # parse and type-check
crust prove spec.crust --out receipt.json               # prove every obligation in Lean
crust verify receipt.json                               # check the receipt again
crust build --list-targets                              # native program shapes
crust compile counter.crust --target sbpf-counter --out counter.so
crust verify-artifact counter.so --abi counter --out counter.json
crust client-gen abi.json --out-dir clients             # Rust and TypeScript
```

## Language in one minute

A function file:

```crust
fn increment(value: u64) -> u64 { value + 1 }
```

A spec with something to prove:

```crust
spec capped_payment {
  chain solana;
  fn allowed(amount: u64, cap: u64) -> bool {
    amount > 0 && amount <= cap
  }
  obligation over_cap_denied {
    statement: "allowed 101 100 = false";
    proof: "by decide";
  }
}
```

- Types are `u64`, `bool` and `str`. Arithmetic traps on overflow, underflow and division by zero.
- `if` needs an `else` when it is a value. There are no loops, imports, structs or generics.
- `statement` and `proof` are Lean 4. In Lean, `u64` values are natural numbers, so state bounds yourself.

Full reference: https://github.com/Solizardking/Crust/blob/main/docs/language.md

## Report results accurately

| Result | You may say | Do not say |
| --- | --- | --- |
| `crust check` passed | The source type-checks | It is correct, or proved |
| `crust prove` verified | Lean proved these statements about the spec | The compiled program is proved |
| `verify-artifact` says `symbolic: proved` | These exact bytes match the declared spec, in Crust's model | It is audited |
| Devnet compare says `match` | Devnet runs exactly these bytes | They are safe, or cannot change |
| A benchmark | The number, the inputs and the rival | Crust is always faster |

## Rules

1. Never ask for, accept or repeat a private key or seed phrase.
2. `crust solana` can create keys and deploy. Do not run it unless the user asks for that exact action and network. Never deploy to mainnet for them.
3. The programs are experimental and unaudited. Do not put real funds behind them.
4. There is no official Crust token unless one is announced on crust.trade and in the repository.
