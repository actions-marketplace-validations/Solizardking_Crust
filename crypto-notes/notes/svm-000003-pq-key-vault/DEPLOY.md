# Deploying the vault

Run all of it on devnet first, then again on mainnet. You sign every step with your own keys. `pqv` and the scripts here never read a Solana keypair and send nothing.

**Order matters.** The verifier's address is compiled into the vault, so the verifier goes first. Both programs must end up immutable before a vault holds more than test amounts. Making a program immutable cannot be undone: a bug found later can only be escaped by withdrawing.

Mainnet rent on 2026-12-22: 0.0284 SOL for the verifier, 0.179 SOL for the vault program and 0.0029 SOL for each vault, plus fees. Check with `solana rent BYTES`. The CLI must be recent enough to deploy sBPF v3; mainnet runs 4.5.

```sh
CLUSTER=devnet                       # then: mainnet-beta
solana config set --url $CLUSTER
```

## 1. The verifier

Build it from lean-svm `f55fdf8` with `lake exe lean-svm build Examples.FnDsa512Verify Examples.FnDsa512Verify.entrypoint -o fndsa512_verify.so --certify`. Its SHA-256 must be `8f1ed507…6ad1`; `scripts/build.sh` stops otherwise.

```sh
solana-keygen new -o verifier-keypair.json
export PQ_VERIFIER_ID=$(solana address -k verifier-keypair.json)
export FNDSA_VERIFIER_SO=$PWD/fndsa512_verify.so
solana program deploy $FNDSA_VERIFIER_SO --program-id verifier-keypair.json --max-len 10872
python3 scripts/verify_deployed.py $CLUSTER $PQ_VERIFIER_ID $FNDSA_VERIFIER_SO
```

## 2. The vault program

```sh
scripts/build.sh                     # builds for PQ_VERIFIER_ID and runs all 16 tests
solana-keygen new -o vault-keypair.json
export PROGRAM=$(solana address -k vault-keypair.json)
solana program deploy target/deploy/pq_key_vault.so --program-id vault-keypair.json
python3 scripts/verify_deployed.py $CLUSTER $PROGRAM target/deploy/pq_key_vault.so
```

## 3. Rehearse with a tiny vault

```sh
pqv keygen --key vault.key           # back it up offline; it is not encrypted
P="--key vault.key --program $PROGRAM --cluster $CLUSTER"
VAULT=$(pqv address $P)
pqv init $P --payer WALLET --blockhash HASH
```

`pqv init` and `pqv withdraw` print an unsigned base64 transaction. Review, sign and send it in the wallet that is `--payer`. Get a fresh `--blockhash` from the RPC's `getLatestBlockhash`, and sign within about a minute.

1. Create the vault.
2. **Withdraw 0 lamports, nonce 0.** This proves on chain that your key can spend, before there is anything to lose.
3. Send in a small amount, then withdraw part of it with nonce 1.
4. Send the step 3 instruction again with a new blockhash. It must fail with custom error 5.
5. Change one byte of a signature. It must fail.

Keep the transaction signatures and slots: they are the receipts that [EVIDENCE.md](EVIDENCE.md) needs.

## 4. Make both programs immutable

Only after step 3 passes on this cluster. This is permanent.

```sh
solana program set-upgrade-authority $PQ_VERIFIER_ID --final
solana program set-upgrade-authority $PROGRAM --final
python3 scripts/verify_deployed.py $CLUSTER $PQ_VERIFIER_ID $FNDSA_VERIFIER_SO --final
python3 scripts/verify_deployed.py $CLUSTER $PROGRAM target/deploy/pq_key_vault.so --final
```

Until both checks pass, an Ed25519 key can still replace the code and empty every vault.

## Before other people's money

Independent review of `program/src/lib.rs` (260 lines) and of the verifier. Neither has had one.
