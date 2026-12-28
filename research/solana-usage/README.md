# LIB-01: Reproducible top-50 Solana usage inventory

Tools and evidence for ranking Solana programs by transaction count over one dated window. Issue: [#1004](https://github.com/Solizardking/Crust/issues/1004).

**The ranking table itself is not in this repository.** It is built from Solscan's program leaderboard, and [Solscan's terms](https://solscan.io/terms-of-service) limit reuse and redistribution. You supply your own snapshot, and Git ignores it. ProgramWatch's [terms](https://www.programwatch.dev/terms) allow research and commercial use but do not mention redistribution, so its snapshot is left out as well.

## What is here

| File | Contents |
| --- | --- |
| [`build_inventory.py`](build_inventory.py) | Offline builder and validator |
| [`fixture/`](fixture/) | Synthetic inputs and expected outputs. Every value is invented |
| [`programs.json`](programs.json) | 23 program identities, each with an official source that states the exact address |
| [`snapshot_receipt.json`](snapshot_receipt.json) | Digests and row tallies for the snapshot reviewed in PR #1028. No figures from either source |
| [`test_build_inventory.py`](test_build_inventory.py) | Offline tests |

## Reproduce offline

From the repository root, with Python 3.10 or newer and no network:

```sh
python3 -B research/solana-usage/build_inventory.py
python3 -B -m unittest discover -s research/solana-usage -v
```

The first command replays the synthetic fixture and fails if the result differs from the expected files.

## Build the real ranking

Put three files in `research/solana-usage/local/`:

| File | Source and format |
| --- | --- |
| `leaderboard.txt` | [Solscan program leaderboard](https://solscan.io/leaderboard/program), 7D, sorted by Total Transactions, at least 50 rows. Select the table text and paste it as is. See [`fixture/leaderboard.txt`](fixture/leaderboard.txt) for the layout |
| `crosscheck.json` | The response from [`programwatch.dev/api/top-programs`](https://programwatch.dev/api-docs) |
| `addresses.csv` | `label,program_id,basis,source` for each of the top 50 labels. See [`fixture/addresses.csv`](fixture/addresses.csv) |

Then run:

```sh
python3 -B research/solana-usage/build_inventory.py --snapshot research/solana-usage/local
```

This writes `inventory.csv` and a full `receipt.json` into that folder. It also compares the result with `snapshot_receipt.json`. A newer snapshot will report `DIFFERS`, because the live page changes. Check the terms of each source before you share the results.

## Metrics

The two sources measure different things. They are kept in separate columns and never combined.

| Source | Metric | Role |
| --- | --- | --- |
| Solscan | Total Transactions over 7 days, failed transactions included | Ranking |
| Solscan | Successful transactions and Interaction Volume in US dollars, over 7 days | Recorded separately |
| ProgramWatch | **Estimated invocations over 24 hours**, cross-program calls included | Cross-check only |

One transaction can invoke a program many times, so invocations are not transactions. ProgramWatch's figures are also estimates: all 100 values in the reviewed snapshot are whole multiples of one number, which matches its statement that it samples blocks. The builder compares the two sources only to test whether a 7-day window is plausible. That is a rough check, not proof, and it does not affect the ranking.

## The reviewed snapshot

The contributor copied it from the page on 2026-12-28 at 19:44 UTC with 7D selected. The cross-check was captured by ProgramWatch on 2026-12-23. The builder parsed 80 rows and ranked the first 50.

- **Core programs are missing from the source.** SPL Token, SPL Token-2022, the System Program and the Associated Token Account program do not appear in the 80 rows, although they are the four most-invoked programs on ProgramWatch. The result is a top 50 of what Solscan ranks, not of every program on Solana.
- **17 of the 50 are officially identified. The other 33 stay `unconfirmed`.** Names were not guessed from address prefixes.
- Some ranked programs almost always fail, so successful transactions have their own column.
- Solscan does not print exact start and end times for its window.
- Transaction count measures activity. It does not measure users, value or safety.

How the 50 addresses were resolved:

| Basis | Programs | Meaning |
| --- | ---: | --- |
| `confirmed_program` | 17 | Label names a program in `programs.json` |
| `short_address` | 23 | First six and last six characters match one full address on ProgramWatch |
| `solscan_copy` | 6 | Full address copied from Solscan by the contributor |
| `solscan_name_check` | 3 | Likely address from ProgramWatch; the contributor opened its Solscan page and confirmed the name |
| `third_party_label` | 1 | Address published under that name by Vybe, not by the project |

## Program identities

`programs.json` links the official repository or documentation page that states each exact address. Repository links are pinned to the commit that was read on 2026-12-28, and the license is the one in the repository at that commit.

- `license: null` means no license file was found, or the source is not public. It does not mean the code is free to reuse.
- `verified_build` is what [OtterSec's registry](https://verify.osec.io) reports. `false` means the pinned source has not been matched to the deployed program.
- The SAGE, Pump.fun and Meteora DLMM entries pin public interface files, decoders or SDKs, not program source.
- The System Program is built into the validator, so its link is to the SDK file that defines its address.

## Limits of the receipts

- SHA-256 digests detect changes. They do not prove who produced the data.
- Without the original snapshot, `snapshot_receipt.json` cannot be replayed. The synthetic fixture shows that the builder works; it says nothing about real usage.
- No individual transactions, signers or wallets were inspected.

## AI-assistance disclosure

Prepared with Claude Code. The contributor copied the Solscan page and checked program names and addresses there. This is not a Crust Bot session.
