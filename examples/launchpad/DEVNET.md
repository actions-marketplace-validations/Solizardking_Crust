# The launchpad on Devnet: what is ready, and what the owner does

**Nothing here has been deployed or signed. The launchpad is experimental and unaudited. Devnet SOL is worthless; use
new keys that hold nothing else.**

## Ready

| Check | Result |
| --- | --- |
| [`devnet.json`](results/devnet.json) | Read from Devnet: sBPF v3 is active, and the token program, system program and rent fit what the launchpad relies on |
| [`receipts/devnet.json`](pq-verifier/receipts/devnet.json) | The verifier built for Devnet's genesis hash, with the hash to expect |
| [`devnet-rehearsal.json`](results/devnet-rehearsal.json) | The walk in a local VM with the Devnet verifier and signatures made for Devnet: 18 steps pass, 29 attacks are refused |

The rehearsal uses a made-up verifier address that nobody holds a key for, so **do not deploy those bytes**. The real
address goes into the program, which changes its bytes, so the proof and the rehearsal are made again in step 3.

The walk graduates at 6.1 SOL, the lowest target the program allows. The EdgeNet run used 85, more than a Devnet
faucet gives out. The program is the same; the target is a value chosen at launch.

## Steps

Run everything from the repository root. Steps marked **owner** need a key or send a transaction.

1. **Tools and the verifier.** Linux x86-64:

   ```sh
   pip install -r requirements-pq.txt z3-solver==5.5.0 solders==0.29.0
   python3 scripts/pq_registry_gate_tools.py
   export PATH="$HOME/.cache/solana/agave-4.4.2/solana-release/bin:$PATH"
   mkdir -p ~/crust-devnet
   (cd examples/launchpad/pq-verifier && cargo-build-sbf --arch v3 --tools-version v1.57 \
     --sbf-out-dir ~/crust-devnet/verifier -- --locked --no-default-features --features devnet)
   ```

2. **Owner: make the keys.** Keep the files outside the repository. Only the addresses are ever shared.
   The build also writes a `-keypair.json` next to the verifier. Ignore it and use these:

   ```sh
   solana-keygen new --outfile ~/crust-devnet/deployer.json
   solana-keygen new --outfile ~/crust-devnet/verifier-program.json
   solana-keygen new --outfile ~/crust-devnet/launchpad-program.json
   (umask 077 && head -c 32 /dev/urandom > ~/crust-devnet/walk.secret)
   ```

3. **Prepare and prove the launchpad for that verifier address.** This reads no key. The proof takes several minutes:

   ```sh
   python3 -m native.launchpad_devnet --verifier ~/crust-devnet/verifier/crust_launch_verifier.so \
     --verifier-address "$(solana address -k ~/crust-devnet/verifier-program.json)" --out-dir ~/crust-devnet/launchpad
   ./crust program ~/crust-devnet/launchpad/launchpad.crust --optimize --jobs 4 --out-dir ~/crust-devnet/proof
   cmp ~/crust-devnet/launchpad/launchpad.so ~/crust-devnet/proof/launchpad.so
   python3 -m native.launchpad_edgenet --network devnet
   ```

   Go on only if every rule is proved, `cmp` prints nothing and the last command says `"ready": true`.

4. **Owner: deploy both programs.** The deployer needs about 1 Devnet SOL. It stays the upgrade authority:

   ```sh
   solana program deploy --url https://api.devnet.solana.com --keypair ~/crust-devnet/deployer.json \
     --program-id ~/crust-devnet/verifier-program.json ~/crust-devnet/verifier/crust_launch_verifier.so
   solana program deploy --url https://api.devnet.solana.com --keypair ~/crust-devnet/deployer.json \
     --program-id ~/crust-devnet/launchpad-program.json ~/crust-devnet/launchpad/launchpad.so
   ```

5. **Owner: run the walk.** The first run stops and prints the address to fund with 13 Devnet SOL. Fund it, then run
   the same command again. It sends about 127 transactions:

   ```sh
   python3 -m native.launchpad_live --network devnet --secret ~/crust-devnet/walk.secret \
     --launchpad "$(solana address -k ~/crust-devnet/launchpad-program.json)" \
     --source ~/crust-devnet/launchpad/launchpad.crust \
     --verifier ~/crust-devnet/verifier/crust_launch_verifier.so --out ~/crust-devnet/devnet-live.json
   ```

   Expect 18 steps passed and 28 attacks refused. The 29th needs an account planted by hand, which only a local VM
   allows. Before the walk, the runner reads both programs back from Devnet and stops if they are not these builds. It
   checks the genesis hash before every transaction and never switches network. If a run stops halfway, make a new
   `walk.secret`: the old one's accounts already exist.

6. **Publish the evidence.** Open a pull request with `devnet-live.json`, the proof receipt and `launchpad.crust`. They
   hold public addresses and signatures only. Never add a key file or `walk.secret`.

## Then: an independent review

Devnet shows that the programs run. It does not show that they are safe. Before anyone considers mainnet, someone who
did not write them should review at least:

- **The rules themselves.** The proof covers the 103 rules that were written, one position at a time.
- **The verifier.** It is Rust, outside the proof, and uses the `solana-ml-dsa` 0.1.0 crate, which has no independent audit.
- **Who can change what.** The upgrade authority of both programs, and the protocol's fee wallet.
- **Graduation.** The internal pool has no withdraw instruction, and swap routers do not know it.

Scope and build steps for a reviewer are in the [audit guide](../../docs/audit-guide.md). Mainnet also needs the owner's
own approval.
