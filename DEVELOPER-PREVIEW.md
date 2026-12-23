# Crust developer preview

Crust is a proof-oriented, Solana-first policy language. The preview is an
offline learning environment, not a deployment target, bridge, or wallet.

## Local Studio

With authorized repository access, run `python3 -m studio` from the root and open
`http://127.0.0.1:8040`. The interface contains a native .crust editor, typed IR
inspection, deterministic scenarios, receipt download, generated Lean obligations,
Shield detached demo, and an opt-in read-only EdgeNet genesis check.
The local host is not a public hosting target. No source, keys, or user-supplied
payloads are submitted to a chain by the Studio. Lean declarations are generated
only, with no attached kernel verdict; replay the downloaded source and pinned
checker separately. See [public release gates](RELEASE-CHECKLIST.md).

## Try it with repository access

From the root, with Python 3.10 or newer:

```sh
python3 -m unittest -v
python3 core.py unlock.crust
python3 preview_targets.py solana.edgenet
python3 preview_targets.py bitcoin.fixture
python3 preview_targets.py ethereum.fixture
python3 preview_targets.py zcash.fixture
```

On Solana, expect `accepted` followed by `already_consumed` for the example
policy. The other targets expect `interface_only` and an unchanged state.
Edit the lamport amount in a copy of `unlock.crust` to try another quote. Use
[P0](P0.md) for the Lean toolchain and model-check steps. An abstract Lean
theorem does not establish compiler correctness or deployed behavior.

| Target | Try today | Not provided |
| --- | --- | --- |
| Solana EdgeNet | Local payment-policy transition, replay refusal, Shield lab | TxV2 signing/submission, mainnet execution |
| Bitcoin | Synthetic BTC and explicit depth profile | UTXO/header validation or settlement |
| Ethereum | Synthetic ETH and finalized evidence profile | EVM execution or receipt proof |
| Zcash | Synthetic transparent ZEC and depth profile | Sapling viewing keys, note handling, or shielded proof |

## Shield: ML-DSA-44 and EdgeNet

Use a virtual environment supported by the pinned cryptography distribution
(Python 3.10+ for this preview):

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-pq.txt
python -m unittest -v tests.test_shield_edgenet
python shield_edgenet.py demo
python shield_edgenet.py probe
```

The demo generates and discards a throwaway key in memory. It uses a maintained
ML-DSA-44 implementation and verifies a detached signature on a synthetic,
domain-separated request. A changed request is refused. This is not Solana
TxV2 serialization or signature verification. No private key is printed or
persisted. The main policy compiler still rejects a request for PQ enforcement.

The probe contacts the fixed [official EdgeNet endpoint](https://edgenet.solana.com/)
only on explicit invocation. It checks `getGenesisHash` against the published
genesis and rejects redirects, malformed responses and unexpected identities.
It trusts the endpoint response, does not verify consensus, and does not attest
that a given feature is active. A cluster reset needs a reviewed pin update.
Neither command connects a wallet, sends a transaction, or attests settlement.

## Public launch boundary

The language and tools are open source, and the hosted products are not. See [LICENSING.md](LICENSING.md). Release any hosted
playground, distributable artifacts, and onboarding surface separately after
reviewing the exact approved distribution scope. A release candidate still needs owner review of the exact files and
audience: check all shipped HTML, assets, source maps, docs and links for private
content; verify anonymous desktop/mobile flows and failure states; record the
release revision and offline test results. Remove restricted links or non-public materials from the public surface. Do not offer a package or source download
until the owner approves a distribution grant for those exact files. The current
repository license does not grant public redistribution rights.
