# Crust SDK

Build a program, prove its rules, and use it from an app. There is one API in two languages:

| | Python | TypeScript |
| --- | --- | --- |
| Compile and prove | `prove(source)` | `prove(path, folder)`, which runs `crust` |
| Make an instruction | `app.instruction(...)` | `await app.instruction(...)` |
| Read an account | `app.decode(...)` | `app.decode(...)` |
| Explain an error code | `app.explain(6002)` | `app.explain(6002)` |
| Check a receipt | `check_receipt(source, receipt)` proves it again | `matchReceipt(receipt, elf, source)` compares hashes |
| Run in a local Solana VM | `LocalVm(build)` | Not included. Use the Python one |

Neither holds a key, signs or contacts a network. They return unsigned instructions for your own wallet or client library. Both are version 0.1.0 and may change before 1.0. They are not on PyPI or npm yet: use them from an install or a checkout.

## Examples

All six run on your machine and start by proving the program they use.

| | Program | Python | TypeScript |
| --- | --- | --- | --- |
| Payments | [`escrow.crust`](../examples/programs/escrow.crust) | [`payments.py`](python/examples/payments.py) | [`payments.ts`](typescript/examples/payments.ts) |
| Token accounting | [`token_escrow.crust`](../examples/programs/token_escrow.crust) | [`token_accounting.py`](python/examples/token_accounting.py) | [`token-accounting.ts`](typescript/examples/token-accounting.ts) |
| Agent policy | [`agent_budget.crust`](../examples/programs/agent_budget.crust) | [`agent_policy.py`](python/examples/agent_policy.py) | [`agent-policy.ts`](typescript/examples/agent-policy.ts) |

```bash
crust python sdk/python/examples/payments.py
node sdk/typescript/examples/payments.ts
```

The Python examples run the program, attack it, and check the balances. The TypeScript examples print the transactions an app would sign. They need Node 22.18 or newer, with nothing to install.

If you used the installer, the repository is in `~/.crust/src`. In a checkout, use `./crust` for `crust`, and set `CRUST=./crust` for the TypeScript examples.

## Python

`crust python app.py` runs a script with Crust's own Python, where `crust_sdk` can be imported.

```python
from pathlib import Path
from crust_sdk import LocalVm, NotProved, prove

try:
    budget = prove(Path("my_program.crust"))     # raises unless every rule is proved
except NotProved as broken:
    raise SystemExit(broken)                     # says which rule, with an input that breaks it

vm = LocalVm(budget)
app, owner, agent, account = vm.app, vm.wallet("owner"), vm.wallet("agent"), vm.address("budget")
opened = vm.send(app.create("Budget", account, payer=owner),
                 app.instruction("open", {"budget": account, "owner": owner}, {"agent": agent, "limit": 100}))
assert opened.ok, opened.error
refused = vm.send(app.instruction("spend", {"budget": account, "agent": agent}, {"amount": 101}))
print(refused.error)                             # required: amount <= budget.limit - budget.spent
```

| Name | What it does |
| --- | --- |
| `build(source)` | Compile only. `source` is text or a `Path`. Raises `CompileError` with a line number |
| `prove(source)` | Compile, then prove the bytes and every rule. Raises `NotProved`, whose `.receipt` has each verdict |
| `Build` | `.name`, `.elf`, `.idl`, `.receipt`, `.sha256`, and `.save(folder)` |
| `check_receipt(source, receipt)` | Prove again. Returns the differences, so an empty list means it holds |
| `App(idl, program_id)` | One program at one address. The methods are below |
| `LocalVm(build)` | A Solana VM in this process: `.wallet`, `.tokens`, `.send`, `.read`, `.lamports`, `.token_amount` |

`build` and `prove` take `network="devnet"` or `"mainnet"` to cover [one network's layout](../docs/write-a-program.md#networks). `LocalVm` does not check signatures: to try an attack, pass the attacker's address where a signer goes.

## TypeScript

`src/index.ts` has no dependencies and also runs in browsers. `src/node.ts` runs the `crust` command and opens its output.

```ts
import { App } from "./sdk/typescript/src/index.ts";
import { prove } from "./sdk/typescript/src/node.ts";

const { idl } = await prove("my_program.crust", "build");        // throws unless every rule is proved
const app = new App(idl, "<your program address>");
const spend = await app.instruction("spend", { budget, agent }, { amount: 60n });
```

To sign and send it with `@solana/web3.js`:

```ts
new TransactionInstruction({
  programId: new PublicKey(spend.programId),
  keys: spend.accounts.map((a) => ({ pubkey: new PublicKey(a.address), isSigner: a.signer, isWritable: a.writable })),
  data: Buffer.from(spend.data),
});
```

`matchReceipt` catches a mix-up between files. It cannot catch a forged receipt, because it proves nothing again. For that, run `crust program <source> --receipt <receipt>`.

## `App`, in both languages

Addresses are base58 strings. A `u64` is an `int` in Python and a `bigint` in TypeScript.

| Method | What it does |
| --- | --- |
| `instruction(name, accounts, args)` | An unsigned instruction. It fills in the system and token programs and the vault authority, and refuses missing or unknown names |
| `create(account, new, payer)` | Solana's create-account instruction, with the right size and reserve. Send it in the same transaction as the instruction that takes a `new` account |
| `authority(holder)` | The address that must own a token vault of `holder` |
| `decode(account, data)` | The fields of an account. First check that your program owns the account |
| `space(account)`, `reserve(account)` | Its size in bytes, and the lamports it always keeps |
| `explain(code)` | An error code in words, such as the `require` line that failed |

## How the two stay the same

[`vectors/`](vectors/) records every instruction the Python examples sent to the VM and what the VM answered. The tests run those examples again and compare. The TypeScript tests must then build the same bytes from the same inputs.

```bash
crust python sdk/python/make_vectors.py --check
node --test sdk/typescript/test/sdk.test.ts
```

## Other folders here

The rest are reference integrations and generated clients for one program each, such as [CTC1](ctc1/README.md), [x402 settlement](x402-settlement/README.md) and [Raydium](../docs/raydium-quote.md). For typed clients in Rust, use [`crust client-gen`](../docs/client-gen.md).
