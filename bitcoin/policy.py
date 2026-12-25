"""The policy language and its compiler to version 0 witness scripts (P2WSH).

    bitcoin policy vault;

    key owner;
    key backup;

    spend now { signed by owner; }
    spend recover { signed by backup; after 144 blocks; }

Nothing here is trusted for the proof: `prove.py` gives Lean the bytes and the policy, and Lean
compares the bytes with its own compiler (`BitcoinPolicy.lean`).
"""
import hashlib
import re
from dataclasses import dataclass

from compiler.errors import CompileError
from compiler.lexer import tokenize

MAX_WAYS, MAX_KEYS, MAX_BLOCKS = 8, 15, 65535
MAX_SCRIPT, MAX_OPS = 3600, 201            # what nodes relay, and what consensus allows
IF, ELSE, ENDIF, DROP, CHECKSIG, CHECKMULTISIG, CSV = 0x63, 0x67, 0x68, 0x75, 0xAC, 0xAE, 0xB2
# Test networks only. Mainnet is left out on purpose: this is an unaudited prototype.
NETWORKS = {"regtest": "bcrt"}
_P = 2**256 - 2**32 - 977                   # the field of secp256k1


@dataclass(frozen=True)
class Way:
    name: str
    keys: tuple                             # names, in the order signatures must follow
    need: int
    blocks: int                             # 0 for no wait


@dataclass(frozen=True)
class Policy:
    name: str
    keys: tuple
    ways: tuple


class _Parser:
    def __init__(self, source):
        self.tokens, self.at = tokenize(source), 0

    @property
    def token(self):
        return self.tokens[self.at]

    def fail(self, message, token=None):
        token = token or self.token
        raise CompileError(message, token.line, token.col)

    def take(self, text):
        if self.token.text != text or self.token.kind == "STRING":
            self.fail(f"expected '{text}', found '{self.token.text or 'end of file'}'")
        self.at += 1

    def seen(self, text):
        if self.token.text == text and self.token.kind != "STRING":
            self.at += 1
            return True
        return False

    def name(self, what):
        token = self.token
        if token.kind != "IDENT" or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,39}", token.text):
            self.fail(f"expected {what}, found '{token.text or 'end of file'}'")
        self.at += 1
        return token.text

    def count(self, what, top):
        token = self.token
        if token.kind != "INT" or len(token.text) > 9 or not 1 <= int(token.text) <= top:
            self.fail(f"{what} must be a whole number from 1 to {top}")
        self.at += 1
        return int(token.text)


def parse(source):
    p = _Parser(source)
    p.take("bitcoin")
    p.take("policy")
    name = p.name("a policy name")
    p.take(";")
    keys, ways, used = [], [], set()
    while p.token.kind != "EOF":
        start = p.token
        if p.seen("key"):
            key = p.name("a key name")
            if key in keys:
                p.fail(f"the key '{key}' is declared twice", start)
            keys.append(key)
            p.take(";")
        elif p.seen("spend"):
            way = _way(p, keys)
            if way.name in (w.name for w in ways):
                p.fail(f"there are two ways to spend called '{way.name}'", start)
            ways.append(way)
            used.update(way.keys)
        else:
            p.fail(f"expected 'key' or 'spend', found '{p.token.text}'")
    if not ways:
        p.fail("a policy needs at least one 'spend': without one, nobody can take the coin")
    if len(ways) > MAX_WAYS:
        p.fail(f"a policy can have at most {MAX_WAYS} ways to spend")
    unused = [k for k in keys if k not in used]
    if unused:
        p.fail(f"the key '{unused[0]}' is never used")
    return Policy(name, tuple(keys), tuple(ways))


def _way(p, declared):
    name = p.name("a name for this way to spend")
    p.take("{")
    signers, need, blocks = None, 1, 0
    while not p.seen("}"):
        start = p.token
        if p.seen("signed"):
            if signers is not None:
                p.fail("'signed by' is given twice", start)
            p.take("by")
            if p.token.kind == "INT":
                need = p.count("the number of signatures", MAX_KEYS)
                p.take("of")
                p.take("(")
                signers = [_known(p, declared)]
                while p.seen(","):
                    signers.append(_known(p, declared))
                p.take(")")
            else:
                signers = [_known(p, declared)]
            if len(set(signers)) != len(signers):
                p.fail("a key is listed twice, so one person's signature would count twice", start)
            if len(signers) > MAX_KEYS:
                p.fail(f"at most {MAX_KEYS} keys fit in one 'signed by'", start)
            if need > len(signers):
                p.fail(f"this needs {need} signatures but lists {len(signers)} key(s)", start)
        elif p.seen("after"):
            if blocks:
                p.fail("'after' is given twice", start)
            blocks = p.count("the wait", MAX_BLOCKS)
            if not p.seen("block"):
                p.take("blocks")
        else:
            p.fail(f"expected 'signed by' or 'after', found '{p.token.text or 'end of file'}'")
        p.take(";")
    if signers is None:
        p.fail(f"'{name}' has no 'signed by': anyone could take the coin")
    return Way(name, tuple(signers), need, blocks)


def _known(p, declared):
    token, key = p.token, p.name("a key name")
    if key not in declared:
        p.fail(f"there is no key called '{key}'", token)
    return key


# ---------------------------------------------------------------- script

def read_key(name, text):
    """A compressed public key that is a point on the curve. A key that is not one could never sign."""
    if re.fullmatch(r"[0-9a-fA-F]{64}", text) or re.fullmatch(r"[5KLc9][1-9A-HJ-NP-Za-km-z]{50,51}", text):
        raise CompileError(f"the key '{name}' looks like a private key. Give the public key, and keep the private one secret")
    if not re.fullmatch(r"0[23][0-9a-fA-F]{64}", text):
        raise CompileError(f"the key '{name}' must be a compressed public key: 66 hex digits that start with 02 or 03")
    x = int(text[2:], 16)
    square = (pow(x, 3, _P) + 7) % _P
    if x >= _P or pow(square, (_P - 1) // 2, _P) != 1:
        raise CompileError(f"the key '{name}' is not a point on Bitcoin's curve, so nobody could sign with it")
    return bytes.fromhex(text)


def _number(n):
    if n <= 16:
        return bytes([0x50 + n])
    data = n.to_bytes((n.bit_length() + 8) // 8, "little")      # one more bit, for the sign
    return bytes([len(data)]) + data


def _code(way, keys):
    out = _number(way.blocks) + bytes([CSV, DROP]) if way.blocks else b""
    pushes = b"".join(b"\x21" + keys[k] for k in way.keys)
    if len(way.keys) == 1:
        return out + pushes + bytes([CHECKSIG])
    return out + _number(way.need) + pushes + _number(len(way.keys)) + bytes([CHECKMULTISIG])


def script(policy, keys):
    """The witness script. Each way but the last is one branch, and the others are in its ELSE."""
    out = b""
    for way in policy.ways[:-1]:
        out += bytes([IF]) + _code(way, keys) + bytes([ELSE])
    out += _code(policy.ways[-1], keys) + bytes([ENDIF]) * (len(policy.ways) - 1)
    ops = 3 * (len(policy.ways) - 1) + sum(1 + 2 * bool(w.blocks) + len(w.keys) for w in policy.ways)
    if len(out) > MAX_SCRIPT or ops > MAX_OPS:
        raise CompileError(f"the script is too large: {len(out)} bytes of {MAX_SCRIPT}, {ops} operations of {MAX_OPS}")
    return out


def witness(policy, name, signatures, code):
    """The witness that spends by way `name`, as a transaction holds it: bottom first, script last.

    `signatures` follow the order of the way's keys."""
    at = [w.name for w in policy.ways].index(name)
    way = policy.ways[at]
    if len(signatures) != way.need:
        raise ValueError(f"'{name}' needs {way.need} signature(s)")
    choice = [b""] * at + [b"\x01"] * (at < len(policy.ways) - 1)
    return [b""] * (len(way.keys) > 1) + list(signatures) + choice[::-1] + [code]


# ---------------------------------------------------------------- address

_CHARS = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def _checksum(values):
    c = 1
    for v in values:
        top, c = c >> 25, (c & 0x1FFFFFF) << 5 ^ v
        for i, g in enumerate((0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)):
            c ^= g if top >> i & 1 else 0
    return c


def address(code, network):
    """BIP 173 address of a version 0 witness program."""
    prefix, program = NETWORKS[network], hashlib.sha256(code).digest()
    bits = int.from_bytes(program, "big") << 4                   # 256 bits padded to 52 groups of five
    data = [0] + [bits >> 5 * i & 31 for i in range(51, -1, -1)]
    head = [ord(c) >> 5 for c in prefix] + [0] + [ord(c) & 31 for c in prefix]
    check = _checksum(head + data + [0] * 6) ^ 1
    return prefix + "1" + "".join(_CHARS[d] for d in data + [check >> 5 * i & 31 for i in range(5, -1, -1)])


def build(source, keys, network):
    """Compile `source` with `keys` (name -> hex). Returns the artifact as plain data."""
    if network not in NETWORKS:
        raise CompileError(f"the network must be one of: {', '.join(NETWORKS)}")
    policy = parse(source)
    missing = [k for k in policy.keys if k not in keys]
    extra = [k for k in keys if k not in policy.keys]
    if missing or extra:
        raise CompileError(f"no public key was given for '{missing[0]}'" if missing else f"the policy has no key called '{extra[0]}'")
    raw = {k: read_key(k, keys[k]) for k in policy.keys}
    if len(set(raw.values())) != len(raw):
        raise CompileError("two names have the same public key, so one person would count as two")
    code = script(policy, raw)
    return policy, code, {
        "schema": "crust/bitcoin-policy/v1", "policy": policy.name, "network": network,
        "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
        "keys": {k: raw[k].hex() for k in policy.keys},
        "witness_script": code.hex(), "witness_script_bytes": len(code),
        "script_pubkey": "0020" + hashlib.sha256(code).hexdigest(), "address": address(code, network),
        "spends": [{
            "name": w.name, "signatures": w.need, "keys": list(w.keys), "after_blocks": w.blocks,
            "transaction_version": 2 if w.blocks else None, "sequence": w.blocks or None,
            # bottom first, as in a transaction
            "witness": [s if isinstance(s, str) else s.hex() for s in witness(
                policy, w.name, [f"<signature {i + 1}>" for i in range(w.need)], code)],
        } for w in policy.ways]}
