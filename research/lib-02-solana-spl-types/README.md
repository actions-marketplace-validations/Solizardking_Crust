# LIB-02: Solana core and SPL types library

Pure local, offline **Python-only serializers** (plus scoped native Crust scalar slice below) for documented public Solana/SPL data
representations. No transaction builder, signing, broadcasting, network,
funds, or production changes. All fixtures are synthetic.

## Contents
- `solana_spl_types.py` — original stdlib-only Python: base58 pubkey
  (32 bytes), lamports↔SOL exact decimal strings, SPL token amount
  format/parse by decimals, strict u64 little-endian, `COption<Pubkey>`,
  SPL Mint (82 bytes) and SPL Token Account (165 bytes) pack/unpack.
- `test_solana_spl_types.py` — 8 unit tests incl. negative controls
  (invalid base58, wrong lengths, overflow, bad COption tag, excess
  decimal places). A 7-byte u64 field fails; it is never padded.
- `../../stdlib/solana_types.crust` — native Crust scalar unit/length helpers
  mirroring `stdlib/amounts.crust` style. Compiler/type-check receipt completed (see Native receipt below);
  this is a scoped native scalar slice, not a complete native SPL port.

## Layouts (offsets)
Mint (82): mint_authority COption 0..36, supply u64 LE 36..44,
decimals u8 44, is_initialized u8 45, freeze_authority COption 46..82.
Token Account (165): mint 0..32, owner 32..64, amount u64 LE 64..72,
delegate COption 72..108, state u8 108, is_native COption<u64> 109..121,
delegated_amount u64 LE 121..129, close_authority COption 129..165.
COption tag is u32 LE: 0=None, 1=Some; other tags are rejected.

## Official source references (accessed 2026-12-28)
- Solana documentation, lamports/SOL and accounts:
  https://solana.com/docs/core/accounts (1 SOL = 1,000,000,000 lamports;
  account address is a 32-byte value displayed base58).
- Solana Program Library, SPL Token program documentation:
  https://spl.solana.com/token (Mint / Token Account state).
- SPL Token source pinned to exact revision: solana-program/token
  commit `a33cf713bb4372a7fdfd530deb43d72db6c5b939`,
  `interface/src/state.rs` (Mint LEN 82, Account LEN 165):
  https://github.com/solana-program/token/blob/a33cf713bb4372a7fdfd530deb43d72db6c5b939/interface/src/state.rs
  Provenance: layouts are public documented facts; all code here is
  original, no third-party code copied. Crust licence: Apache 2.0.

## Crust vs Python (honest scope)
| Piece | Crust (`.crust`) | Python-only |
|---|---|---|
| Lamports/SOL constants, Mint/Account/pubkey lengths | yes | mirrored |
| `sol_whole`, `sol_remainder_lamports`, `lamports_from_sol_whole` (checked u64) | yes | mirrored |
| Decimals predicates: display subset 0..18, full u8 field 0..255 | yes | mirrored |
| Base58 pubkey encode/decode | no | yes |
| Lamports/token-amount decimal-string format/parse | no | yes |
| Strict u64 LE, `COption<Pubkey>`, Mint (82B) / Token Account (165B) pack/unpack | no | yes |

The byte/string serializers are Python-only in this submission and are not
claimed as a native Crust port. The native part is the scalar helper module
above, compiler-checked as shown below. Porting the serializers natively
would need byte-array/string support in the fn layer used here; that is
documented as remaining scope, not silently implied.

Decimals, precisely: the SPL Mint `decimals` field is a **u8, 0..255**
(`is_spl_decimals_u8_field`; Mint pack/unpack accepts the full range).
The display format/parse helpers accept only the **0..18 subset**
(`is_display_decimals`; legacy alias `is_valid_spl_decimals`). A Mint with
decimals 19..255 therefore packs/unpacks, but display formatting rejects it.

## Native receipt (maintainer review follow-up)
```
./crust check stdlib/solana_types.crust
  -> stdlib/solana_types.crust: ok
./crust compile --target python stdlib/solana_types.crust
  -> compiled (python backend)
python3 research/lib-02-solana-spl-types/verify_native.py
  -> type-check: ok; generated python backend: ok
  -> ALL 41 comparisons + 2 trap checks passed
     (interpreter == generated backend == independent Python reference,
      incl. sol_whole(1500000000)=1, remainder=500000000,
      is_display_decimals(19)=False, is_spl_decimals_u8_field(19)=True,
      lamports_from_sol_whole(18446744074) traps in both)
```
Scope note: sBPF/program build not applicable (scalar fn module, not a program).

## Reproduce
```
cd research/lib-02-solana-spl-types
python3 -m unittest -v test_solana_spl_types.py
python3 verify_native.py   # from repo root: research/.../verify_native.py
```
Exact result: `Ran 8 tests ... OK`. Example: raw amount 258 packs to
little-endian hex `0201000000000000`; zero pubkey base58 is
`11111111111111111111111111111111`; 1,500,000,000 lamports = `1.5` SOL.
See `receipt.json` for SHA-256 of each delivered file.

## Scope and limitations
Classic SPL Token layouts only; Token-2022 extensions are out of scope
(their base 82/165-byte prefixes match, extension data is not parsed).
Decimals: the on-chain SPL Mint `decimals` field is a full u8
(0..255) and pack/unpack preserves all u8 values. The 0..18 limit is
only this library's display subset for format/parse helpers (exact
decimal-string convenience), not a protocol limit.

## Implemented where
| Capability | Crust (.crust) | Python-only |
|---|---|---|
| lamports/SOL constants, whole/remainder, lengths | yes, scalar helpers | yes |
| decimals predicates (display 0..18 vs u8 field 0..255) | yes, scalar helpers | yes |
| base58 pubkey encode/decode | no | yes |
| SPL amount format/parse strings | no | yes |
| u64 LE / COption / Mint 82B / Token Account 165B pack-unpack | no | yes |

Native-port limits: current .crust helpers are scalar u64/bool only;
byte-array/string serializers above remain Python-only until compiler
support/receipt for them is demonstrated. This is not a full native port.

## Reference comparison vectors (interpreter == generated backend == Python reference)
| Input | Expected |
|---|---|
| sol_whole(1500000000) | 1 |
| sol_remainder_lamports(1500000000) | 500000000 |
| lamports_from_sol_whole(2) | 2000000000 |
| spl_mint_len() / spl_token_account_len() / pubkey_len() | 82 / 165 / 32 |
| display decimals 18 / 19 | valid / invalid for display subset |
| Mint decimals field 255 | preserved by pack/unpack (u8) | This is educational local
serialization, not a deployed-code or on-chain correctness guarantee.

AI-assisted (Muse), disclosed; independently verified locally.
Signed-off-by: franklin52448-max <franklin52448@gmail.com>
