"""Crust PQ registry verifier: intents bound to the CLAWD PQ Key Registry.

An independent Python implementation of the clawd-pq-verifier v0.2 format,
replayed against the Rust crate's shared vectors. The verdict itself is the
Crust function in stdlib/pq_registry.crust, run through the Crust interpreter.

Signatures: ML-DSA-44 through the pinned `cryptography` provider (pure mode,
empty context). FN-DSA-512 and SLH-DSA have no provider here; a policy that
needs one returns "Unsupported", never "ok".

Host-only research code. No RPC, no PDA derivation, no account
authentication, no signing, no transactions. The caller supplies an
authenticated registry record, the trusted context and clock, and a durable
nonce. Unaudited; do not use it to authorize anything real.
"""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from compiler import interp

LEAF_TAG = b"clawd-pqkr-v1:leaf"
NODE_TAG = b"clawd-pqkr-v1:node"
ROOT_TAG = b"clawd-pqkr-v1:root"
MAX_KEYS = 8
U64_MAX = (1 << 64) - 1

# Registrable in the mainnet-deployed program (source 9eeb6f0).
SCHEMES = {
    0x0001: ("fn-dsa-512", 897, 666),
    0x0010: ("slh-dsa-sha2-128s", 32, 7856),
    0x0011: ("slh-dsa-shake-128s", 32, 7856),
    0x0020: ("ml-dsa-44", 1312, 2420),
}
ML_DSA_44 = 0x0020
# The signature profile behind each id (evidence/evidence-v1.schema.json). Not hashed or
# signed. 0x0001 is fn-dsa 0.4.0's pre-standard format: not Falcon round-3, whose keys
# have the same length and are refused by it, and not FIPS 206, which is not final.
SCHEME_VERSIONS = {
    0x0001: "fn-dsa-draft-0.4.0",
    0x0010: "slh-dsa-fips205",
    0x0011: "slh-dsa-fips205",
    0x0020: "ml-dsa-fips204",
}
RECORD_LEN = 120
DISCRIMINATOR = b"CLWDPQKR"

_POLICY = interp.load_module((Path(__file__).parent / "stdlib" / "pq_registry.crust").read_text())


def domain(scheme_id):
    return b"clawd:registry-intent:" + SCHEMES[scheme_id][0].encode() + b":v1\x00"


def _b32(value):
    if not isinstance(value, bytes) or len(value) != 32:
        raise ValueError("expected 32 bytes")
    return value


def _u64(value):
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= U64_MAX:
        raise ValueError("expected u64")
    return value


@dataclass(frozen=True)
class Intent:
    genesis: bytes
    registry: bytes
    verifier: bytes
    authority: bytes
    commitment: bytes
    action_digest: bytes
    nonce: int
    expires_slot: int

    def __post_init__(self):
        for f in ("genesis", "registry", "verifier", "authority", "commitment", "action_digest"):
            _b32(getattr(self, f))
        _u64(self.nonce)
        _u64(self.expires_slot)

    def signing_bytes(self, scheme_id):
        return (domain(scheme_id) + self.genesis + self.registry + self.verifier
                + self.authority + self.commitment + self.action_digest
                + self.nonce.to_bytes(8, "little") + self.expires_slot.to_bytes(8, "little"))


@dataclass(frozen=True)
class Expected:
    genesis: bytes
    registry: bytes
    verifier: bytes
    authority: bytes
    action_digest: bytes
    current_slot: int

    def __post_init__(self):
        for f in ("genesis", "registry", "verifier", "authority", "action_digest"):
            _b32(getattr(self, f))
        _u64(self.current_slot)


@dataclass(frozen=True)
class Record:
    authority: bytes
    commitment: bytes
    scheme_ids: tuple

    @classmethod
    def from_account_data(cls, b):
        """Strict decode of the deployed 120-byte account (bytes only)."""
        if len(b) != RECORD_LEN or b[:8] != DISCRIMINATOR or b[8] != 1:
            raise ValueError("not a v1 CLAWD registry record")
        n = b[9]
        if not 1 <= n <= MAX_KEYS or any(b[10:16]) or any(b[80 + 2 * n:96]):
            raise ValueError("noncanonical CLAWD registry record")
        ids = tuple(int.from_bytes(b[80 + 2 * i:82 + 2 * i], "little") for i in range(n))
        if any(s not in SCHEMES for s in ids) or any(a >= c for a, c in zip(ids, ids[1:])):
            raise ValueError("unsupported or unsorted schemes")
        if int.from_bytes(b[104:112], "little") > int.from_bytes(b[112:120], "little"):
            raise ValueError("registered slot after updated slot")
        return cls(bytes(b[16:48]), bytes(b[48:80]), ids)


def leaf_hash(scheme_id, key):
    return sha256(LEAF_TAG + scheme_id.to_bytes(2, "little") + len(key).to_bytes(4, "little") + key).digest()


def node_hash(left, right):
    return sha256(NODE_TAG + left + right).digest()


def commitment_from_root(authority, key_count, root):
    return sha256(ROOT_TAG + authority + bytes([key_count]) + root).digest()


def parse_proof(b):
    """index:u8 || key_count:u8 || n:u8 || n * (side:u8 || sibling:32)."""
    if len(b) < 3:
        raise ValueError("short proof")
    index, key_count, n = b[0], b[1], b[2]
    if len(b) != 3 + 33 * n:
        raise ValueError("bad proof length")
    steps = []
    for i in range(n):
        side, sib = b[3 + 33 * i], b[4 + 33 * i:36 + 33 * i]
        if side > 1:
            raise ValueError("bad proof side")
        steps.append((side == 1, bytes(sib)))
    return index, key_count, steps


def _shape(count, index):
    if count == 0 or index >= count:
        return None
    shape, n, i = [], count, index
    while n > 1:
        if i ^ 1 < n:
            shape.append((i ^ 1) < i)
        i //= 2
        n = (n + 1) // 2
    return shape


def verify_inclusion(authority, commitment, scheme_id, key, proof):
    index, key_count, steps = proof
    if scheme_id not in SCHEMES or len(key) != SCHEMES[scheme_id][1] or key_count > MAX_KEYS:
        return False
    shape = _shape(key_count, index)
    if shape is None or shape != [left for left, _ in steps]:
        return False
    acc = leaf_hash(scheme_id, key)
    for left, sib in steps:
        acc = node_hash(sib, acc) if left else node_hash(acc, sib)
    return commitment_from_root(authority, key_count, acc) == commitment


def _verify_ml_dsa_44(key, message, signature):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PublicKey
    try:
        MLDSA44PublicKey.from_public_bytes(key).verify(signature, message)
        return True
    except (InvalidSignature, ValueError):
        return False


def _signature_status(intent, signed):
    """First failure in order: (supported, valid). Mirrors the Rust loop."""
    for scheme_id, key, _proof, sig in signed:
        if len(sig) != SCHEMES[scheme_id][2]:
            return True, False
        if scheme_id != ML_DSA_44:
            return False, False
        if not _verify_ml_dsa_44(key, intent.signing_bytes(scheme_id), sig):
            return True, False
    return True, True


def verify_all_and_advance(intent, expected, record, signed, required, next_nonce):
    """Returns (verdict, new_next_nonce). `signed` holds (scheme_id, key,
    proof_bytes, signature) tuples; `required` the scheme ids that must all sign."""
    _u64(next_nonce)
    binding_ok = (intent.genesis == expected.genesis and intent.registry == expected.registry
                  and intent.verifier == expected.verifier and intent.authority == expected.authority
                  and intent.action_digest == expected.action_digest
                  and record.authority == expected.authority and intent.commitment == record.commitment)
    required = list(required)
    policy_ok = (bool(required) and len(signed) == len(required)
                 and all(s in SCHEMES for s in required) and len(set(required)) == len(required)
                 and all(sum(1 for x in signed if x[0] == s) == 1 for s in required))
    keys_registered = False
    parsed = []
    if policy_ok:
        try:
            parsed = [(s, k, parse_proof(p), sig) for s, k, p, sig in signed]
        except ValueError:
            parsed = None
        keys_registered = parsed is not None and all(
            proof[1] == len(record.scheme_ids) and proof[0] < len(record.scheme_ids)
            and record.scheme_ids[proof[0]] == s
            and verify_inclusion(record.authority, record.commitment, s, k, proof)
            for s, k, proof, _sig in parsed)
    supported, valid = (_signature_status(intent, parsed)
                        if policy_ok and keys_registered else (True, False))
    verdict = interp.call(_POLICY, "registry_intent_verdict", binding_ok, expected.current_slot,
                          intent.expires_slot, intent.nonce, next_nonce, policy_ok,
                          keys_registered, supported, valid)
    return verdict, interp.call(_POLICY, "nonce_after", verdict, next_nonce)
