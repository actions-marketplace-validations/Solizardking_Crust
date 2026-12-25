# PQ Crust — cryptographic agility preview

**Write the logic. Check the evidence. Never silently downgrade.**

This follow-up to [PR #34](https://github.com/Solizardking/Crust/pull/34)
keeps publisher artifact attestations separate from detached application
signature checks. It implements a bounded fixture verifier; it does not
upgrade a blockchain's consensus or settlement protocol.

## Research basis

Babbush et al., *Securing Elliptic Curve Cryptocurrencies against Quantum
Vulnerabilities: Resource Estimates and Mitigations* (April 2026),
[arXiv:2603.28846v2](https://arxiv.org/abs/2603.28846v2),
sections VI–VII and IX, motivates defensive inventory, migration of vulnerable
authorization mechanisms, cryptographic agility, and explicit consideration
of proof-system, privacy, and consensus dependencies. The paper's research
estimates are projections, not a claim that a cryptographically relevant
quantum computer exists today. This project does not implement quantum attacks,
recover keys, scan third-party accounts, or move dormant assets.

The initial algorithm choices follow NIST's
[PQC standards](https://csrc.nist.gov/Projects/Post-Quantum-Cryptography):
FIPS 204 ML-DSA for signatures, FIPS 205 SLH-DSA as a possible future
alternative, and FIPS 203 ML-KEM for future key establishment. A KEM is not
payload encryption. Encryption, finality, and authorization are distinct
requirements. No custom cryptographic primitives are introduced.

## Implemented now

- `stdlib/pq.crust`: actual Crust function policy, interpreted at the
  verification boundary and differential-tested against generated Python.
- `pq_shield.py`: offline ML-DSA-44 and conjunctive Ed25519 + ML-DSA-44
  verification using the pinned cryptography provider in requirements-pq.txt.
  Hybrid means BOTH signatures, not either one. This is an application-specific
  detached format, not an interoperable composite-signature standard.
- A trusted fixture enrollment binds target, synthetic network label, subject,
  authority role, epoch, suite, and exact public keys. The application chooses
  the trusted enrollment and expected intent independently of a signature.
- Signed bytes bind all scope fields plus the request ID and payload SHA-256.
  Public keys and signatures have strict lengths. No untrusted receipt boolean
  can authorize verification. Unknown, malformed, weaker, or unsupported inputs
  fail closed; missing provider or policy errors return false.
- `PqShield.lean`: abstract acceptance-model theorem source. Kernel replay
  is pending; it is not a proof of cryptographic hardness, the Python library,
  serializer, source compiler, native instructions, or a chain.
- The current adapter negotiation rules are untouched. No live adapter is enabled.

The detached format uses a fixed NUL-terminated domain and compact sorted
ASCII JSON. Intent metadata is validated, while payloads are limited to 4096
bytes and represented by a digest. Fixture network labels cannot name a live
network. The verification API confirms signatures only: it has no nonce store,
durable enrollment registry, time source, or transaction authority; verifying
the same expected intent twice is allowed. Key enrollment authenticity and the
selection of the expected intent are responsibilities of the fixture caller.
A signed digest provides integrity, not confidentiality.

## CLAWD PQ Key Registry intents

`pq_registry.py` is a second, independent implementation of the
clawd-pq-verifier v0.2 intent format: an intent bound to a record of the CLAWD
PQ Key Registry, whose program on Solana mainnet stores PQ key commitments.
The registry stores commitments only. Nothing here makes it verify signatures.

- The verdict is the Crust function `registry_intent_verdict` in
  `stdlib/pq_registry.crust`. Its checks run in a fixed order: binding,
  expiry, nonce, nonce exhaustion, signer policy, key inclusion, provider
  support, signature. `nonce_after` advances the nonce only on "ok".
  `permits_live_authorization` is always false.
- Python does the byte work: the registry's Merkle leaf, node and commitment
  hashes, canonical proof parsing, a strict 120-byte record decoder, and the
  per-scheme signing bytes.
- ML-DSA-44 is verified with the pinned provider. FN-DSA-512 and both
  SLH-DSA-128s variants have no provider here, so a policy that needs one
  returns "Unsupported", never "ok".
- `test_pq_registry_verifier` replays the Rust crate's 11 shared vectors and
  the registry's own 4 account vectors. Both files are pinned by SHA-256 in
  `fixtures/`. Every ML-DSA-44 case and every pre-signature rejection matches
  Rust exactly. The other schemes' accepted cases return "Unsupported". No
  case Rust rejects is accepted. The policy matrix checks all 256
  combinations of the eight failure conditions in both the interpreter and
  the generated Python.

```sh
python -m unittest -v tests.test_pq_registry_verifier
```

This is off-chain and synthetic. It does no RPC, PDA derivation or account
authentication, keeps no nonce store, and signs nothing.

## Migration inventory (design only)

| Chain profile | Separate dependencies to review | Current PQ capability |
| --- | --- | --- |
| Bitcoin | UTXO spending authorization; scripts/wallet policies | Detached synthetic evidence only |
| Solana | Account, program upgrade, validator and token authorities | Detached synthetic evidence only; EdgeNet identity probe remains separate |
| Ethereum | EOA/smart-wallet authorization, contract administrators, consensus and data-availability commitments | Detached synthetic evidence only |
| Zcash Sapling | Spending authorization, note encryption and proof system | Detached synthetic evidence only; no Sapling privacy upgrade |

Inventory categories are defensive planning roles, not proof of a capability
on a network. A valid detached signature cannot migrate an account, change
protocol finality, revoke a key, or establish historical confidentiality.

## Stateful signer model (research only)

`ShrincsState.lean` belongs to CLAWD SHRINCS Research. It models only the
signer state of a stateful hash-based path, with no hash, key, signature or
wire format, and nothing in Crust calls it. Under any interleaving of reserve,
release, crash and restore events it proves that:

- released one-time indices strictly increase, so none is reused, and all stay
  inside the budget;
- the durable counter has moved past an index before that index is released;
- an exhausted counter refuses;
- after any restore, whatever counter it brings back, the stateful path
  releases nothing.

Two negative controls show that trusting a restored counter, or releasing
before persisting, does reuse an index.

The restore result assumes the signer can tell that a restore happened.
That assumption is now named in the model: `RestoreDetected` is a property
of the step function, and `never_reuse_checked` restates the no-reuse
result with it as a hypothesis. The cases the assumption excludes are
modelled as negative results. A silent rollback — `stepSilent`, whose
restore does not disable the signer — releases an index twice, as does a
pair of clones of one signer (`ClonePair`): both clones inherit the same
counter and release the same index on a machine-checked trace. The second
assumption is named too: a clone trace that delivers every event to one
clone (`SingleLive`) is safe again (`clones_single_live_no_reuse`). A
stateful design therefore has to enforce restore detection and a single
live instance — or an equivalent mechanism — for the one-time-index
guarantee; the model itself provides neither. None of this is evidence
about SHRINCS or BIP-363 security, or about any hardware's rollback
resistance.

The model also contains that equivalent mechanism: a trusted monotonic
counter that lives outside the backed-up state and that a restore cannot
set (`stepAttOn`). A restore is honoured only when the counter value it
presents has caught up with the trusted counter, and a signer whose
local counter lags the trusted one cannot reserve until it catches up.
Under that check the silent rollback is rejected
(`silent_rollback_rejected`), an attested restore can keep signing
without reuse (`attested_restore_continues`, `attested_never_reuse`),
and two clones sharing one trusted counter cannot release the same
index on any trace (`attested_clones_no_reuse`) — no restore-detection
or single-live assumption. The same construction with the counter
present but never consulted reuses an index in both settings
(`unattested_rollback_reuses`, `unattested_clones_reuse`). Whether any
real counter has the modelled property — never decreasing, never set by
a restore — is a hardware assumption the model states but does not
discharge.

```sh
lean ShrincsState.lean
```

## Local reproduction

Use Python 3.10+ and the existing optional pinned provider, in a venv:

```sh
python -m pip install --only-binary=:all: -r requirements-pq.txt
python -m compiler check stdlib/pq.crust
python -m unittest -v tests.test_pq_shield
python -m pq_shield
lean PqShield.lean
```

The last command requires the repository's pinned Lean toolchain. Audit the
printed axiom sets; merely generating or storing the source is not a proof.
The crypto tests require a working ML-DSA provider. They generate ephemeral
fixture keys in memory and never sign chain transactions.

The local deterministic policy matrix covers 192 combinations
(3 modes × 4 suites × 2^4 boolean inputs); the positive crypto matrix covers
32 combinations (4 chain profiles × 2 suites × 4 roles). Further cases check
mutations, wrong keys, missing signatures, provider failures, and wrong suite.
Raw signature sizes for the accepted suite choices are 2420 bytes for
ML-DSA-44 and 2484 bytes for the hybrid; enrolled public keys consume 1312
and 1344 bytes respectively. These are raw detached bytes, not native
transaction sizes, compute-unit measurements, or compressed representations.

## Next gates

1. Kernel-check the acceptance model and separately establish implementation
   correspondence. Keep Prover model suggestions untrusted until Lean checks.
2. Independently review the wire format and provider, test vectors, bounded
   parsing, enrollment rotation, revocation, freshness, and replay state.
3. Integrate actual key registry evidence only after chain-native verification
   and finality guarantees are established. Never infer native protection from
   a detached signature or publisher attestation.
4. Specify reviewed ML-KEM + authenticated encryption using a standard protocol,
   explicit key separation, and separate tests. No encryption fallback.
5. Benchmark exact byte sizes and verifier costs independently; investigate
   transport compression without weakening signatures or compressing secrets with
   attacker-controlled data. Do not claim compressed signatures are equivalent
   without independent canonical decode checks.
6. Stay offline until target-specific adapters, an independent runtime and
   model/executable correspondence tests are separately reviewed. No migration,
   deployment, chain signing, or transaction submission is part of this PR.

