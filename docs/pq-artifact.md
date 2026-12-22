# PQ Crust: offline artifact attestations

This preview uses the existing pinned cryptography backend and the standardized
ML-DSA-44 signature algorithm, not a new primitive. It authenticates artifact
bytes against a publisher public key you obtained through a trusted channel.
It does not check a registry record, a Lean proof, any chain, or transaction
authorization. Plan key onboarding and rotation before relying on it for a release.

Install the source CLI's optional dependency in a virtual environment:
```sh
python -m pip install --only-binary=:all: -r requirements-pq.txt
python -m unittest tests.test_pq_attestation -v
```

Generate the exact signing bytes for your own offline signing service:
```sh
python -m crustcli pq payload hello.so --network solana-edgenet --out hello.attestation.bin
```

With the raw ML-DSA-44 signature and a separately trusted raw ML-DSA-44
publisher public key (never take the latter from the untrusted download):
```sh
python -m crustcli pq verify hello.so --network solana-edgenet \
  --trusted-key publisher.mldsa44.pub --signature hello.mldsa44.sig
```

The payload is the ASCII domain `crust/pq/artifact-attestation/v1` plus a NUL plus
canonical sorted compact ASCII JSON. Signed fields bind schema, algorithm,
bytes, SHA-256, expected network, and pinned genesis (null for offline).
Network is selected by the operator, never by the untrusted artifact.
This is a locally asserted scope, not a network read. Exit 0 means signature
matched; 2 means invalid signature or changed binding; 3 means malformed
inputs, missing dependency, or I/O failure. It contains no signer, private
key handling, network connection, or broadcast. The public preview package
does not claim to bundle this optional backend.

Standard: https://csrc.nist.gov/pubs/fips/204/final
