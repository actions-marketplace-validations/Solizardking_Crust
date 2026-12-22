#!/usr/bin/env python3
"""Run svm-000003 end to end in LiteSVM: registry, ML-DSA-44 verifier and gate.

    python3 -m native.pq_registry_gate --verifier PATH [--out PATH]

Three programs run in one local LiteSVM, and every account the gate reads is written by a program:

* the registry: the exact bytes on Solana devnet (examples/pq-registry-gate/registry);
* the verifier: built from examples/pq-registry-gate/verifier;
* the gate: built here from program.crust.

``scenarios`` covers what should pass and what an attacker would try, including one who can forge
Ed25519 signatures after the cutover. Nothing here touches a network. All keys are fixed test values.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path

import pq_registry as R
from compiler import sbpf_pq_registry_gate as G

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "examples/pq-registry-gate"
SOURCE = HERE / "program.crust"
REGISTRY_SHA256 = "b8630c65d17731e4bb15538622cb9f4341b1db394600738be261fdc92c58518c"
VERIFIER_SHA256 = (HERE / "verifier/program.so.sha256").read_text().split()[0]
CUTOVER = G.CUTOVER_SLOT
GENESIS = hashlib.sha256(b"crust-pq-registry-gate:test-only:genesis").digest()
STAGE_LEN, CHUNK = 40 + 1312 + 2420, 900
SCHEME_KEYS = {0x0001: 897, 0x0010: 32, 0x0011: 32}     # filler keys for multi-key sets


class Failed(Exception):
    pass


def seed(name):
    return hashlib.sha256(b"crust-pq-registry-gate:test-only:" + name.encode()).digest()


def action(name="pay"):
    return seed("action:" + name)


def pq_key(name):
    from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PrivateKey
    return MLDSA44PrivateKey.from_seed_bytes(seed("pq:" + name))


def key_set(public, others=()):
    """(commitment builder, scheme ids, opening proof of the ML-DSA key), as the registry defines them."""
    keys = sorted([(s, bytes([s]) * SCHEME_KEYS[s]) for s in others] + [(R.ML_DSA_44, public)])
    index = [s for s, _ in keys].index(R.ML_DSA_44)
    level, i, steps = [R.leaf_hash(s, k) for s, k in keys], index, []
    while len(level) > 1:
        if i ^ 1 < len(level):
            steps.append(bytes([i & 1]) + level[i ^ 1])
        level = [R.node_hash(*level[j:j + 2]) if j + 1 < len(level) else level[j] for j in range(0, len(level), 2)]
        i //= 2
    proof = bytes([index, len(keys), len(steps)]) + b"".join(steps)
    return lambda authority: R.commitment_from_root(authority, len(keys), level[0]), [s for s, _ in keys], proof


class World:
    def __init__(self, verifier_elf, gate_elf=None):
        from solders import __version__
        from solders.litesvm import LiteSVM
        from solders.pubkey import Pubkey
        registry = gzip.decompress((HERE / "registry/devnet-registry.so.gz").read_bytes())
        if hashlib.sha256(registry).hexdigest() != REGISTRY_SHA256:
            raise Failed("the registry fixture is not the devnet program")
        self.runtime, self.pk = f"LiteSVM (solders {__version__})", Pubkey.from_bytes
        self.vm = LiteSVM()
        self.gate_id = seed("gate-program")
        self.gate_elf = gate_elf or G.compile_pq_registry_gate(SOURCE.read_text(encoding="utf-8"))
        for program, elf in ((G.REGISTRY_PROGRAM, registry), (G.VERIFIER_PROGRAM, verifier_elf),
                             (self.gate_id, self.gate_elf)):
            self.vm.add_program(self.pk(program), elf)
        self.payer = self.wallet("fee-payer")
        self.fresh = 0
        self.slot(1000)

    def wallet(self, name):
        from solders.keypair import Keypair
        pair = Keypair.from_seed(seed("ed25519:" + name))
        if self.vm.get_balance(pair.pubkey()) in (None, 0):
            self.vm.airdrop(pair.pubkey(), 10 ** 10)
        return pair

    def slot(self, slot):
        clock = self.vm.get_clock()
        clock.slot = slot
        self.vm.set_clock(clock)

    def send(self, instructions, signers=(), units=None):
        """(custom error code or 0, compute units)."""
        from solders.compute_budget import set_compute_unit_limit
        from solders.message import Message
        from solders.transaction import Transaction
        if units:
            instructions = [set_compute_unit_limit(units), *instructions]
        self.vm.expire_blockhash()
        tx = Transaction([self.payer, *signers], Message(instructions, self.payer.pubkey()), self.vm.latest_blockhash())
        self.wire = len(bytes(tx))
        if self.wire > 1232:
            raise Failed(f"a {self.wire}-byte transaction does not fit in a packet")
        result = self.vm.send_transaction(tx)
        if hasattr(result, "err"):
            code = getattr(result.err().err, "code", None)
            if code is None:
                raise Failed(f"unexpected runtime error {result.err()} {result.meta().logs()}")
            return code, result.meta().compute_units_consumed()
        return 0, result.compute_units_consumed()

    def ix(self, program, data, *accounts):
        """accounts: (address, signer, writable)"""
        from solders.instruction import AccountMeta, Instruction
        return Instruction(self.pk(program), data, [AccountMeta(self.pk(bytes(k)), s, w) for k, s, w in accounts])

    # --- registry ---
    def record_address(self, authority):
        from solders.pubkey import Pubkey
        return bytes(Pubkey.find_program_address([b"pq-key-registry", authority], self.pk(G.REGISTRY_PROGRAM))[0])

    def registry(self, wallet, tag, keys=None):
        """tag 0 Register, 1 Replace, 2 Remove, through the registry program itself."""
        who = bytes(wallet.pubkey())
        data = bytes([tag])
        if keys:
            commitment, schemes, _ = keys
            data += commitment(who) + bytes([len(schemes)]) + b"".join(s.to_bytes(2, "little") for s in schemes)
        return self.send([self.ix(G.REGISTRY_PROGRAM, data, (who, True, True), (self.record_address(who), False, True),
                                  (bytes(32), False, False))], [wallet])

    # --- verifier ---
    def account(self, space):
        from solders.keypair import Keypair
        from solders.system_program import CreateAccountParams, create_account
        self.fresh += 1
        pair = Keypair.from_seed(seed(f"account:{self.fresh}"))
        rent = self.vm.minimum_balance_for_rent_exemption(space)
        return pair, create_account(CreateAccountParams(from_pubkey=self.payer.pubkey(), to_pubkey=pair.pubkey(),
                                                        lamports=rent, space=space, owner=self.pk(G.VERIFIER_PROGRAM)))

    def must(self, result):
        if result[0]:
            raise Failed(f"a setup step failed with {result[0]}")
        return result[1]

    def stage(self, key_and_signature):
        stage, create = self.account(STAGE_LEN)
        address, writer = bytes(stage.pubkey()), bytes(self.payer.pubkey())
        units = self.must(self.send([create, self.ix(G.VERIFIER_PROGRAM, b"\0", (address, True, True), (writer, True, False))],
                                    [stage]))
        for at in range(0, len(key_and_signature), CHUNK):
            units += self.must(self.write(address, at, key_and_signature[at:at + CHUNK]))
        self.stage_units = units
        return address

    def write(self, stage, at, raw, writer=None):
        writer = writer or self.payer
        return self.send([self.ix(G.VERIFIER_PROGRAM, b"\1" + at.to_bytes(2, "little") + raw, (stage, False, True),
                                  (bytes(writer.pubkey()), True, False))], [] if writer is self.payer else [writer])

    def verify(self, wallet, pq, keys, name="pay", last=2 * CUTOVER, nonce=0, **change):
        """Sign an intent and have the verifier check it: (code, CU, verdict address, intent digest)."""
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        who = bytes(wallet.pubkey())
        commitment, _, proof = keys
        intent = R.Intent(genesis=GENESIS, registry=G.REGISTRY_PROGRAM, verifier=G.VERIFIER_PROGRAM, authority=who,
                          commitment=commitment(who), action_digest=action(name), nonce=nonce, expires_slot=last)
        message = intent.signing_bytes(R.ML_DSA_44)
        public = pq.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        signature = change.get("signature", lambda s: s)(pq.sign(message))
        stage = self.stage(public + signature)
        verdict, create = change["verdict"] if "verdict" in change else self.account(G.VERDICT_LEN)
        address = bytes(verdict.pubkey())
        signs = change.get("signs", True)
        self.must(self.send([create], [verdict])) if create else None
        data = (b"\2" + change.get("authority", who) + GENESIS + change.get("action", action(name))
                + nonce.to_bytes(8, "little") + change.get("sent_last", last).to_bytes(8, "little") + change.get("proof", proof))
        code, units = self.send([self.ix(G.VERIFIER_PROGRAM, data, (stage, False, False), (address, signs, True))],
                                [verdict] if signs else [], units=1_400_000)
        self.last_verdict = verdict
        return code, units, address, hashlib.sha256(message).digest()

    # --- gate ---
    def gate(self, wallet, verdict, digest, signed, record=None):
        who = bytes(wallet.pubkey())
        accounts = [verdict, record or self.record_address(who)]
        before = [self.vm.get_account(self.pk(a)) for a in accounts]
        result = self.send([self.ix(self.gate_id, digest, (accounts[0], False, False), (accounts[1], False, False),
                                    (who, signed, False))], [wallet] if signed else [])
        if [self.vm.get_account(self.pk(a)) for a in accounts] != before:
            raise Failed("the gate changed an account")
        return result

    def plant(self, name, data, owner):
        """Put bytes at an address directly: an account that some other program made."""
        from solders.account import Account
        address = seed("planted:" + name)
        self.vm.set_account(self.pk(address), Account(10 ** 9, data, self.pk(owner)))
        return address


def enrolled(verifier_elf, others=()):
    """A world in which one wallet registered one ML-DSA key before the cutover."""
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    w = World(verifier_elf)
    owner, pq = w.wallet("owner"), pq_key("owner")
    keys = key_set(pq.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw), others)
    w.must(w.registry(owner, 0, keys))
    return w, owner, pq, keys


def attacker_keys():
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    pq = pq_key("attacker")
    return pq, key_set(pq.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw))


def scenarios(verifier_elf):
    """Yields (group, description, code, expected code, compute units)."""
    new = lambda others=(): enrolled(verifier_elf, others)

    # What should pass, for every number of registered keys.
    for others in ((), (0x0001,), (0x0001, 0x0010), (0x0001, 0x0010, 0x0011)):
        w, owner, pq, keys = new(others)
        code, units, verdict, digest = w.verify(owner, pq, keys)
        yield "verifier", f"valid signature, {len(others) + 1} registered key(s)", code, 0, units
        code, units = w.gate(owner, verdict, digest, True)
        yield "gate", f"both signatures before the cutover, {len(others) + 1} key(s)", code, 0, units
    w, owner, pq, keys = new()
    _, _, verdict, digest = w.verify(owner, pq, keys)
    yield "gate", "PQ signature alone before the cutover", *_r(w.gate(owner, verdict, digest, False), 6100)
    w.slot(CUTOVER - 1)
    yield "gate", "PQ signature alone in the last slot before the cutover", *_r(w.gate(owner, verdict, digest, False), 6100)
    w.slot(CUTOVER)
    yield "gate", "PQ signature alone from the cutover slot", *_r(w.gate(owner, verdict, digest, False), 0)
    w.slot(2 * CUTOVER)
    yield "gate", "the intent's last slot", *_r(w.gate(owner, verdict, digest, False), 0)
    w.slot(2 * CUTOVER + 1)
    yield "gate", "one slot after the intent's last slot", *_r(w.gate(owner, verdict, digest, True), 6104)

    # Someone who can forge the owner's Ed25519 signature after the cutover.
    bad_pq, bad_keys = attacker_keys()
    for how in ("Replace", "Remove and Register"):
        w, owner, pq, keys = new()
        w.slot(CUTOVER)
        if how == "Replace":
            w.must(w.registry(owner, 1, bad_keys))
        else:
            w.must(w.registry(owner, 2))
            w.must(w.registry(owner, 0, bad_keys))
        code, _, verdict, digest = w.verify(owner, bad_pq, bad_keys)
        w.must((code, 0))                         # the attacker's own signature is valid
        yield "gate", f"forged Ed25519 after the cutover: {how} with the attacker's key", *_r(w.gate(owner, verdict, digest, True), 6105)
    w, owner, pq, keys = new()
    w.slot(CUTOVER)
    code, units, verdict, digest = w.verify(owner, bad_pq, bad_keys)
    w.must((code, 0))
    yield "gate", "forged Ed25519 and the attacker's unregistered key", *_r(w.gate(owner, verdict, digest, True), 6103)

    # The owner's own changes, and requests that do not match.
    w, owner, pq, keys = new()
    _, _, verdict, digest = w.verify(owner, pq, keys)
    yield "gate", "another action than the signed one", *_r(w.gate(owner, verdict, action("other"), True), 6101)
    stranger = w.wallet("stranger")
    w.must(w.registry(stranger, 0, keys))
    yield "gate", "another wallet with the same key, own record", *_r(w.gate(stranger, verdict, digest, True), 6103)
    yield "gate", "another wallet, the owner's record", *_r(
        w.gate(stranger, verdict, digest, True, record=w.record_address(bytes(owner.pubkey()))), 6102)
    w.must(w.registry(owner, 1, bad_keys))
    yield "gate", "the key was replaced before the cutover", *_r(w.gate(owner, verdict, digest, True), 6103)
    w.must(w.registry(owner, 2))
    yield "gate", "the record was removed", *_r(w.gate(owner, verdict, digest, True), G.ERR_ACCOUNTS)

    # Look-alike accounts that other programs own.
    w, owner, pq, keys = new()
    _, _, verdict, digest = w.verify(owner, pq, keys)
    raw = lambda address: bytes(w.vm.get_account(w.pk(address)).data)
    fake = w.plant("record", raw(w.record_address(bytes(owner.pubkey()))), seed("another-program"))
    yield "gate", "a copy of the record owned by another program", *_r(w.gate(owner, verdict, digest, True, record=fake), 6100)
    fake = w.plant("verdict", raw(verdict), seed("another-program"))
    yield "gate", "a copy of the verdict owned by another program", *_r(w.gate(owner, fake, digest, True), 6100)

    # What the verifier must refuse. A refused verdict stays empty, so the gate refuses it as well.
    flip = lambda at: lambda s: s[:at] + bytes([s[at] ^ 1]) + s[at + 1:]
    tail = keys[2]
    cases = [(f"signature with byte {at} changed", {"signature": flip(at)}, 6204) for at in (0, 31, 32, 1200, 2335, 2336, 2419)]
    cases += [("signature of zeros", {"signature": lambda s: bytes(len(s))}, 6204),
              ("another action than the signed one", {"action": action("other")}, 6204),
              ("a later last slot than the signed one", {"sent_last": 2 * CUTOVER + 1}, 6204),
              ("another authority than the signed one", {"authority": seed("other")}, 6204),
              ("key count changed in the proof", {"proof": bytes([0, 2, 0])}, 6202),
              ("index out of range", {"proof": bytes([1, 1, 0])}, 6202),
              ("no keys", {"proof": bytes([0, 0, 0])}, 6202),
              ("an extra proof step", {"proof": bytes([0, 1, 1]) + bytes(33)}, 6202),
              ("the verdict account does not sign", {"signs": False}, 6200)]
    for name, change, want in cases:
        code, units, verdict, digest = w.verify(owner, pq, keys, **change)
        yield "verifier", name, code, want, units
        if any(raw(verdict)):
            raise Failed(f"{name}: the refused verdict is not empty")
        if w.gate(owner, verdict, digest, True)[0] != 6101:
            raise Failed(f"{name}: the gate did not refuse the empty verdict")
    w3, owner3, pq3, keys3 = new((0x0001, 0x0010))
    proof = keys3[2]
    code, units, *_ = w3.verify(owner3, pq3, keys3, proof=proof[:3] + bytes([proof[3] ^ 1]) + proof[4:])
    yield "verifier", "a proof step on the wrong side", code, 6202, units
    changed = bytearray(proof)
    changed[10] ^= 1
    code, units, *_ = w3.verify(owner3, pq3, keys3, proof=bytes(changed))
    yield "verifier", "a changed sibling gives another commitment, so the signature fails", code, 6204, units
    code, units, *_ = w.verify(owner, pq, keys, last=999)
    yield "verifier", "an intent that has already expired", code, 6203, units
    w.must(w.verify(owner, pq, keys)[:2])
    code, units, *_ = w.verify(owner, pq, keys, nonce=1, verdict=(w.last_verdict, None))
    yield "verifier", "a verdict account that is already filled", code, 6201, units
    stage = w.stage(b"")
    code, units = w.write(stage, 0, b"x", writer=stranger_of(w))
    yield "verifier", "a stage written by someone else", code, 6200, units


def stranger_of(w):
    return w.wallet("stranger")


def _r(result, want):
    return result[0], want, result[1]


def run(verifier_elf):
    rows = [{"program": g, "case": c, "exit": code, "expected": want, "compute_units": units}
            for g, c, code, want, units in scenarios(verifier_elf)]
    wrong = [r for r in rows if r["exit"] != r["expected"]]
    if wrong:
        raise Failed(f"unexpected results: {json.dumps(wrong)}")
    w, owner, pq, keys = enrolled(verifier_elf)
    w.verify(owner, pq, keys)
    top = max(r["compute_units"] for r in rows if r["program"] == "verifier" and not r["exit"])
    return {"schema": "crust/pq-registry-gate-litesvm/v1", "runtime": w.runtime, "network": "local",
            "programs": {"registry": {"sha256": REGISTRY_SHA256, "is": "the bytes on Solana devnet"},
                         "verifier": {"sha256": hashlib.sha256(verifier_elf).hexdigest(), "bytes": len(verifier_elf)},
                         "gate": {"sha256": hashlib.sha256(w.gate_elf).hexdigest(), "bytes": len(w.gate_elf),
                                  "cutover": CUTOVER}},
            "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
            "stage": {"transactions": 1 + -(-3732 // CHUNK), "compute_units": w.stage_units},
            "verifier_cu_max": top, "transaction_cu_limit": 1_400_000,
            "cases": rows, "keys": "test-only, derived from fixed seeds", "authorization": False}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--verifier", required=True, type=Path)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    elf = args.verifier.read_bytes()
    if hashlib.sha256(elf).hexdigest() != VERIFIER_SHA256:
        raise SystemExit("this is not the recorded verifier build (examples/pq-registry-gate/verifier/program.so.sha256)")
    text = json.dumps(run(elf), indent=2) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
