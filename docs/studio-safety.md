# How Studio handles keys, networks and builds

| Rule | What Studio does |
| --- | --- |
| Keys stay with you | There is no field for a private key. Requests that carry one are refused. Messages are signed in your own wallet, and deploys run from your own terminal |
| Mainnet is read-only | Studio reads balances and accounts. It gives no mainnet deploy commands unless whoever runs the server sets `CRUST_STUDIO_MAINNET=1`, and even then it never signs or sends |
| Builds are confined | Each build runs in its own process, with no server secrets, a 30-second deadline, 20 seconds of CPU, 3 GB of memory and four builds at a time. On Linux systems that allow it, the process has no network |
| Links | **Copy link** puts the whole file in the part of the address after `#`, which browsers do not send to a server. Anyone with the link can read the file. Opening a link never replaces a file you changed, and never builds anything until you ask |
| Quotas | 30 builds a minute for each network address |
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
- Key detection knows common field names and the JSON array format. It does not recognise every way to paste a key.
- Quotas are held in memory and restart with the server.
- Any GitHub account can sign in, so sign-in limits abuse but does not end it. See the open items in the [audit guide](audit-guide.md).
