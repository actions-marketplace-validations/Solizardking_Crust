# How Studio handles keys, networks and builds

| Rule | What Studio does |
| --- | --- |
| Keys stay with you | There is no field for a private key. Requests that carry one are refused. Messages are signed in your own wallet, and deploys run from your own terminal |
| Mainnet is read-only | Studio reads balances and accounts. It gives no mainnet deploy commands unless whoever runs the server sets `CRUST_STUDIO_MAINNET=1`, and even then it never signs or sends |
| Builds are confined | Each build runs in its own process, with no server secrets, a 30-second deadline, 20 seconds of CPU, 3 GB of memory and four builds at a time. On Linux systems that allow it, the process has no network |
| Links | **Copy link** puts the whole file in the part of the address after `#`, which browsers do not send to a server. Anyone with the link can read the file. Opening a link never replaces a file you changed, and never builds anything until you ask |
| Quotas | 30 builds a minute for each network address. On the hosted Studio, Crust faucet claims are limited per caller and per cluster wallet. Registered bot claims are also limited per handle. A rejected claim does not spend the other faucet quotas. New bot handles are limited per caller and globally |
| Cluster airdrop | `POST /api/solana/airdrop` stays available on local Studio. Hosted Studio refuses it; the playground uses the Crust faucet |
| Cloud machines need GitHub | On the hosted Studio you sign in with GitHub before you can start or use a cloud machine, job or task. That sign-in asks for no repository access; pushing to GitHub is a separate one that does. Each account gets 10 starts in 10 minutes, and only its own machines. Editing, checking and compiling need no account |
| Networks prove themselves | EdgeNet, devnet and mainnet show as verified only after the endpoint returns the pinned genesis hash. A custom RPC gets the same check |

## Evidence for a build

Each build shows a panel, and `POST /api/compile-native` returns the same data as `evidence`:

- **SHA-256** of the source and the output, and whether two builds gave the same bytes.
- **Toolchain:** the Crust commit when the host reports it, a hash over every compiler source file, and the Python version.
- **Proof scope:** only proofs about these exact bytes, with the receipt. Otherwise it says that nothing is proved.
- **Replay:** `sbpf-token`, `sbpf-token-supply`, `sbpf-ctc1-vault`, `sbpf-draft-amm` and `sbpf-finance-full` run in a local Solana VM on each build. Other targets say "Not run".

**Build and prove** does more. `POST /api/prove-program` compiles a `program` file, proves its bytes and every rule with Z3 in the same confined process, and returns the receipt that `crust program` writes. If a rule fails, Studio shows an input that breaks it and does not offer the program for download. If the proof runs out of time, Studio says that nothing was proved. You can [check the receipt yourself](FIVE-MINUTES.md#check-a-receipt), so you don't have to trust the server.

Change the source and the panel says that it is out of date. A replay is a test, not a proof, and neither is a security audit.

## Limits

- The genesis check shows which network an endpoint claims to serve. A dishonest endpoint can still lie about balances.
- Key detection knows common and nested secret field names, the JSON array format, a pasted 64-byte base58 secret key, a 128-character hex encoding of 64 bytes, and token-shaped secret markers. Marker checks use token boundaries and a minimum length, so ordinary source, names, branches, and commands that merely contain a marker substring stay accepted. It does not recognise every way to paste a key. Requests nested deeper than the scan limit, or with too many values, are refused. SHA-256 digests, public keys, and GitHub tokens on the push route stay accepted.
- Faucet claims and local airdrops require a canonical prime-order wallet address. Program ids and PDAs stay accepted on read routes.
- Quotas are held in memory and restart with the server.
- New-handle limits slow faucet farming by minting fresh bot names. They do not bind a handle to a wallet, so rotating network addresses can still mint more handles over time.
- Any GitHub account can sign in, so sign-in limits abuse but does not end it. See the open items in the [audit guide](audit-guide.md).
