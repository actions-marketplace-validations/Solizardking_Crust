# Evidence ledger

Labels: **model proof**, **signature conformance**, **executable**, **author-reported**. See [svm-000001's EVIDENCE.md](../svm-000001-solana-pq-authorization/EVIDENCE.md) for what each one means. Everything below was run on 2026-12-22.

## Model proof

| Claim | Where | Checked |
|-|-|-|
| A classical key alone never spends; both signatures are needed before the cutover; FN-DSA alone suffices from it; an expired withdrawal never spends; a used nonce never spends again; an accepted withdrawal keeps the rent floor and conserves lamports | [`spec/pq_key_vault.crust`](spec/pq_key_vault.crust), [`receipts/pq_key_vault.receipt.json`](receipts/pq_key_vault.receipt.json) | `crust prove` and `crust verify`, 6 of 6, Lean 4.36.0, with kernel replay |

The model has unbounded integers and takes "the signature is valid" as an input.

## Signature conformance

| Claim | Vectors | Implementation |
|-|-|-|
| A published Falcon round-3 key cannot create a vault, and its signature is refused | Record 0 of the round-3 `falcon512-KAT.rsp`, member SHA-256 `dd75c946fdedef4ec46a2bee7e10c65c9126f1a839b9ced6921fd45f7354b5cd` | the vault and verifier ELFs |

Conformance to FIPS 206 is pending: the standard is not final and has no official vectors.

## Executable

| Figure | Value | Where it ran | Subject |
|-|-|-|-|
| FN-DSA-512 verifier, rebuilt from lean-svm `f55fdf8459abdfc9fa30a6e44dd2fc4aeae5582c` | 10,872 bytes, sBPF v3, SHA-256 `8f1ed507b61d8862ef663387679813de9913bc1cf8d9dcf2a52db9e225ea6ad1`, equal to the published digest | local build; two lemmas (`tables_inverse`) and two proof modules the program does not use were left out to fit memory | verifier ELF |
| Create a vault | 13,000 to 16,001 CU over the runs here, 1,207-byte transaction, 986-byte account | LiteSVM 0.18.3 | vault ELF, 69,392 bytes, SHA-256 `30ca66af47595ea8b040a2524efca52e373b0bec99777655eb58c403ba79c9ef` when built for the test verifier id |
| Withdraw, FN-DSA only | 548,570 to 561,545 CU, 992-byte transaction | LiteSVM 0.18.3 | same |
| Withdraw, hybrid | 548,846 to 562,179 CU, 1,089-byte transaction | LiteSVM 0.18.3 | same |
| Refused, with nothing changed: a zero signature; another key's signature; a changed amount, destination or expiry; a wrong nonce, cluster or context; a flipped signature bit; replay; expiry; the missing or wrong classical signer before cutover; a substituted verifier; a look-alike account; paying below rent; a vault paying itself; creating a vault with another policy or twice | 15 tests | LiteSVM 0.18.3 | [`program/tests/litesvm.rs`](program/tests/litesvm.rs) |
| `pqv` key generation, address, creation, withdrawal and replay refusal | 1 test, both policies | LiteSVM 0.18.3 | [`client/tests/cli.rs`](client/tests/cli.rs) |
| Mainnet accepts sBPF v3 programs and refuses to deploy or finalize older ones | active since slots 428,976,000 and 479,952,000 | mainnet feature accounts | `5cC3foj77CWun58pC51ebHFUWavHWKarWyR5UUik7dnC`, `B8JJXCy5amZyWG9r7EnUYLwzXSXTxG7GZ1qZ1qggo83g` |

Compute varies with the key, the message and the address bump. The verifier alone reached 634,990 CU over 30,000 fuzz cases (lean-svm PR #37), so `pqv` asks for 800,000.

## Author-reported (receipt pending)

| Claim | Why no receipt yet |
|-|-|
| Devnet and mainnet deployment | Not done. [DEPLOY.md](DEPLOY.md) names the receipts to link. |
