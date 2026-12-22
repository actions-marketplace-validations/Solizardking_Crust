"""Post-quantum signature conformance against public NIST test vectors.

    python3 -m conformance.pq                 # run every track on the vendored subset
    python3 -m conformance.pq run --full      # run on the full fetched vector set
    python3 -m conformance.pq fetch           # download + hash-check the full set
    python3 -m conformance.pq verify-vectors  # check vendored subset hashes only

Results are ``signature-conformance`` evidence: they say an implementation
reproduced published known-answer tests for one scheme. They are not model
proofs, not executable or on-chain evidence, and not an audit. See
docs/pq-conformance.md.
"""

SUITE_VERSION = "0.1.0"
RESULT_SCHEMA = "crust.pq-conformance.result/v1"
EVIDENCE_CLASS = "signature-conformance"
EVIDENCE_NOTE = (
    "Known-answer conformance of a signature implementation against published test "
    "vectors. Kept distinct from model proofs (Lean/kernel evidence) and from executable "
    "or on-chain evidence (receipts, deployed programs); it implies neither.")
DISCLAIMER = (
    "Passing means the named library build reproduced the listed public vectors in this "
    "environment. It is not an audit, not a side-channel or constant-time assessment, not "
    "FIPS 140 / CAVP validation, and not on-chain verification. All keys are public test "
    "keys from the vectors and must never hold value.")
SCHEMES = ("ml-dsa", "slh-dsa", "falcon", "fn-dsa")
