# Crustacean: Crust omnichain message lab

Crustacean is the message layer Crust uses to let chain models talk to each
other. One source declares `chain omni;`. The compiler produces five separate
Lean model packages (Solana, Bitcoin, Ethereum, Zcash and Cardano), with
per-target file hashes and unchanged shared theorem statements. It does not
emit native sBPF, Script, EVM or Plutus bytecode.

An 86-byte versioned fixture frame carries a source chain, a destination
chain, an emitter, a receiver, a sequence number and a value. The demo sends a
number from Solana to Ethereum and back, then delivers one frame across each
of the 20 ordered pairs of chains, offers every frame to all five inboxes
(the 80 wrong ones refuse it), refuses each replay, and passes one value
around a five-hop ring. No real chain IDs, wallets, bridge contracts, tokens,
RPC, signing, or network calls are used.

```sh
out=$(mktemp -d)
python3 -m crustcli omni chains/omni/message.crust --out-dir "$out/build"
python3 -m chains.omni.roundtrip "$out/build"
python3 -m chains.omni.replay_proofs --lean "$(elan which lean)"
python3 -m unittest tests.test_omnichain -v
```

Each of the five model packages has the same five obligations, 25 in all:
reject an unverified message, an untrusted emitter, a wrong destination and a
consumed message; accept when the trusted predicates hold. Lean 4.36.0 checks
all 25 locally. The runtime fixture checks message length and routing and
keeps an in-memory replay set. These proofs cover the admission rule, not the
Python codec, the persistence of a replay log, chain consensus, transport
authentication or native executable equivalence. Identities are synthetic
bytes shaped like each chain's native width; the transport verdict is a
fixture input. This is offline routing between models, not a bridge.

## What to borrow from Harmonic

[Aristotle](https://github.com/harmonic-ai/aristotle) accepts formal Lean
problems or guides formalization from informal input. [Harmonic's paper](
https://harmonic.fun/pdf/Aristotle_IMO_Level_Automated_Theorem_Proving.pdf)
describes combining formal Lean proof search with informal lemma generation
and formalization. Crust should preserve a fixed statement and context and
treat any generated proof as a candidate, never a verdict. The new
offline gate rechecks the pinned models and statement hashes with Lean,
requires a reported axiom list, and refuses unreviewed axioms. No
external prover is called. A later opt-in Aristotle adapter should return
a candidate for this same local replay, not upgrade a service response to
kernel-checked status. Candidate proof scripts need an isolated checker
without secrets or ambient network access.

## Path to live testnet messaging

Use an established transport such as [Wormhole's verified message
interface](https://wormhole.com/docs/protocol/infrastructure/vaas/), not
custom signatures or proof primitives. A reviewed adapter must derive the
verification verdict and emitter from verified transport evidence, pin
both testnet environments and the expected application addresses, enforce
a finality policy, and atomically consume a replay identifier with delivery
in destination-chain state. The fixture's Boolean verdict and in-memory
set are not substitutes for these. Next build and compare two native
receivers against the same codec vectors, then demonstrate an authenticated
message-only round trip on Solana Devnet and Ethereum Sepolia. Asset bridges
are out of scope.

## Anchor the audit on Bitcoin Ordinals

```sh
python3 -m chains.omni.ordinal --lean "$(elan which lean)" --out-dir ./proof-anchor
```

This prepares two publicly reviewable files from a fresh kernel replay:
`ordinal-payload.json` is compact inscription content, while
`proof-audit.json` includes statement hashes, the checker version, and
reported axioms. Pass `--full-report` to embed that audit in the inscription
payload. Neither mode embeds the complete Lean proof text. The Crust source
includes the proof scripts; retain the exact source and audit for
independent replay. Verification: extract the inscription body byte-for-byte
after confirmation; compare it with the archived payload, compare the audit's
SHA-256 against `audit_sha256`, then run the same pinned Lean replay. Hashes
do not preserve missing source, and Bitcoin timestamps inclusion of data,
not whether a theorem is true. Keep private material out of both files.

The output is data, **not** an inscription transaction. The
[Ordinal Theory Handbook](https://docs.ordinals.com/inscriptions.html)
describes the commit/reveal mechanism. Rehearse on signet first; review the
exact public bytes, fees, and recipient before any mainnet reveal. This
tool never estimates fees, handles keys, signs, or broadcasts.
