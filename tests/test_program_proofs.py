"""The six deployed programs are proved, and the prover itself is put on trial."""
import hashlib
import json
import random
import struct
import unittest
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path

if not find_spec("z3"):
    raise unittest.SkipTest("needs z3-solver")

from verify import programs
from verify.exact import MAX, W, Input, Machine, Unproved, explore
from verify.programs import DIVIDERS, PROGRAMS, Accept, Reject, prove, prove_spec

ROOT = Path(__file__).resolve().parents[1]
RECEIPT = ROOT / "verify/receipts/program-proofs.json"
PROGRAM_ID = bytes(range(1, 33))
build = lru_cache(None)(programs.program_elf)


class Bytes:
    """A concrete serialized input, for the machine and the specifications."""

    def __init__(self, raw):
        self.raw = raw

    def word(self, off):
        return struct.unpack_from("<Q", self.raw, off)[0]

    def byte(self, off):
        return self.raw[off]


def serialize(accounts, ix, program_id=PROGRAM_ID):
    """Solana's aligned input format, written independently of verify/abi.py."""
    raw = struct.pack("<Q", len(accounts))
    for a in accounts:
        raw += struct.pack("<4B4x", 255, a["signer"], a["writable"], a["executable"]) + a["key"] + a["owner"]
        raw += struct.pack("<QQ", 1_000_000_000, len(a["data"])) + a["data"]
        raw += bytes(-len(a["data"]) % 8 + 10240 + 8)
    return raw + struct.pack("<Q", len(ix)) + ix + bytes(-len(ix) % 8) + program_id + bytes(64)


def account(data, key=b"k" * 32, owner=PROGRAM_ID, signer=1, writable=1):
    return {"data": data, "key": key, "owner": owner, "signer": signer, "writable": writable, "executable": 0}


def words(*values):
    return struct.pack(f"<{len(values)}Q", *values)


class Draw:
    """Random inputs that favour boundaries and valid shapes."""

    def __init__(self, seed):
        self.r = random.Random(seed)

    def u64(self):
        r = self.r
        return r.choice((0, 1, 2, 999, 1000, 1001, (1 << 32) - 1, 1 << 32, (1 << 63) - 1, 1 << 63, MAX - 1, MAX,
                         r.randrange(1 << r.randrange(1, 65)), r.randrange(W), r.randrange(W)))

    def odd(self):
        return self.r.random() < 0.06

    def hello(self):
        return [], b""

    def counter(self):
        size = 16 if self.odd() else 8
        return [account(self.r.choice((words(self.u64()), words(MAX)))[:8].ljust(size, b"\0"),
                        signer=not self.odd(), writable=not self.odd())], b""

    def checked_debit(self):
        before, amount = self.u64(), self.u64()
        after = self.u64() if self.odd() else (before - amount) % W
        return [], words(before, amount, after)[:16 if self.odd() else 24]

    def finance(self):
        r, op = self.r, self.r.randrange(8, 16)
        bounds = {9: [MAX, 1000, MAX, 1 << 40, 500, MAX, 1, 1, 1], 10: [MAX, 1 << 62, 1 << 62, 1 << 62] * 2 + [1],
                  11: [1 << 40, 1 << 24, 1 << 40, 1 << 24, 1 << 32, 3, 1, 1, 1],
                  12: [1, 1 << 32, 1 << 32, 256, 1 << 45, 100, 1, 1, 1],
                  13: [13, 17000, 17000, 17000, 66, 1 << 17, 1_500_000, 1 << 26, 1 << 41],
                  14: [51_000_000, 51_000_000, 21_000_000, 1 << 25, 1 << 25, 1, 1, 1, 1]}.get(op, [MAX] * 9)
        v = [self.u64() if self.odd() else r.randrange(b + 1) for b in bounds]
        if op == 12 and not self.odd():
            v[3] = 1024 * r.randrange(32, 257)
        return [account(bytes(48), writable=not self.odd())], words(op, *v)[:72 if self.odd() else 80]

    def token(self):
        r, mint, key = self.r, b"m" * 32, b"s" * 32
        nonce, epoch, have = self.u64(), r.choice((0, 1, 1, 7)), self.u64()
        cell = lambda who, balance, n: (b"CTC1" + bytes([self.odd(), 0, 0, 0]) + (b"n" * 32 if self.odd() else mint)
                                        + who + words(balance, n, epoch))
        a = account(cell(b"x" * 32 if self.odd() else key, have, nonce), key, signer=not self.odd())
        b = account(cell(b"d" * 32, self.u64() if r.random() < .3 else r.randrange(W - min(have, MAX)), 0), b"d" * 32)
        amount = self.u64() if r.random() < .3 else r.randrange(have + 1)
        return [a, b], words(amount, self.u64() if self.odd() else nonce, epoch)

    def draft_amm(self):
        import draft_amm_reference as ref
        r = self.r
        tag = r.choice((ref.INIT, ref.SWAP_X_FOR_Y, ref.SWAP_X_FOR_Y, ref.SWAP_Y_FOR_X, ref.SWAP_Y_FOR_X, 5))
        kind = r.choice((0, ref.POOL_HEADER)) if tag == ref.INIT else 9 if self.odd() else ref.POOL_HEADER
        minimum = self.u64() if r.random() < .3 else r.randrange(2)
        return [account(words(kind, self.u64(), self.u64()), writable=not self.odd())], words(tag, self.u64(), minimum)

    def case(self, name):
        return getattr(self, name.replace("-", "_"))()


def run_model(name, raw):
    """(code, logs, writes) from the prover's machine on a concrete input."""
    machine = Machine(build(name), Bytes(raw))
    kind, _ = machine.run()
    assert kind == "exit"
    code = machine.reg[0]
    return code, tuple(machine.logs), {} if code else {k: v for k, v in machine.stores.items() if v != Bytes(raw).word(k)}


def run_spec(name, raw):
    want = PROGRAMS[name].spec(Bytes(raw))
    if isinstance(want, Reject):
        return want.code, (), {}
    return 0, tuple(want.logs), {k: v for k, v in want.writes.items() if v != Bytes(raw).word(k)}


class ProofTest(unittest.TestCase):
    def test_every_program_is_proved_and_matches_the_receipt(self):
        saved = {p["program"]: p for p in json.loads(RECEIPT.read_text(encoding="utf-8"))["programs"]}
        self.assertEqual(set(saved), set(PROGRAMS))
        for name in PROGRAMS:
            with self.subTest(name):
                row = prove(name, build(name))
                self.assertEqual(row["status"], "proved", row.get("reason"))
                self.assertEqual(row["elf_sha256"], saved[name]["elf_sha256"])

    def test_a_program_does_not_satisfy_another_specification(self):
        for name, other in (("counter", "hello"), ("hello", "counter"), ("finance", "counter")):
            self.assertEqual(prove(name, build(other))["status"], "not proved")


class BrokenProgramTest(unittest.TestCase):
    """One changed instruction must cost the proof."""

    def broken(self, name, index, **change):
        elf = bytearray(build(name))
        at = 120 + 8 * index
        row = dict(zip(("op", "regs", "off", "imm"), struct.unpack_from("<BBhi", elf, at)))
        self.assertNotEqual({**row, **change}, row)
        struct.pack_into("<BBhi", elf, at, *{**row, **change}.values())
        return prove(name, bytes(elf))["status"]

    def test_hello_with_another_message(self):
        self.assertEqual(prove("hello", build("hello").replace(b"Hello, world", b"Hello, w0rld"))["status"], "not proved")

    def test_counter_that_wraps(self):
        self.assertEqual(self.broken("counter", 15, op=0x1d), "not proved")

    def test_amm_fee_and_reserve_checks(self):
        self.assertEqual(self.broken("draft-amm", 63, imm=4), "not proved")       # 0.4% fee
        self.assertEqual(self.broken("draft-amm", 293, op=0xbd), "not proved")    # may drain the pool
        self.assertEqual(self.broken("draft-amm", 303, off=0), "not proved")      # reserve wraps

    def test_amm_rare_division_correction(self):
        """Knuth's digit correction runs for few inputs; sampling would likely miss a bug there."""
        self.assertEqual(self.broken("draft-amm", 272, imm=-2), "not proved")
        self.assertEqual(self.broken("draft-amm", 445, op=0x9f), "not proved")


class ProverTest(unittest.TestCase):
    def test_paths_cover_real_inputs(self):
        """For each concrete input some explored path has only true facts, so no case was dropped."""
        draw = Draw(3)
        for name in ("counter", "token", "draft-amm", "finance"):
            seen = []
            splits = ((10400, range(9, 15)), (10448, (1, 2))) if name == "finance" else None

            def check(path):
                machine = Machine(build(name), Input(path))
                for off, values in splits or ():
                    machine.input.split(off, values)
                if name == "draft-amm":  # the lemma turns the divider into one exact quotient
                    machine.run(cuts={d.start: programs._quotient_step(
                        lambda R: R[6] * R[7], lambda R: R[8], d.done, d.overflow) for d in DIVIDERS})
                else:
                    machine.run()
                seen.append((path.facts, path.meaning))
            explore(check)
            for _ in range(60):
                raw = Bytes(serialize(*draw.case(name)))
                self.assertTrue(any(holds(facts, meaning, raw) for facts, meaning in seen), name)

    def test_divider_paths_cover_real_operands(self):
        r, d = random.Random(5), DIVIDERS[0]
        seen = []

        def check(path):
            m = Machine(build("draft-amm"), Input(path))
            m.reg[2], m.reg[9], m.reg[5], m.reg[4] = (*(path.fresh(n) for n in ("d", "hi", "lo")), (1 << 32) - 1)
            path.assume((m.reg[2] - (1 << 63)).p)
            path.assume((m.reg[2] - m.reg[9] - 1).p)
            m.run(d.normal, (d.done, d.overflow))
            seen.append((path.facts, path.meaning))
        explore(check)
        for i in range(400):
            k = r.choice((1 << 63, MAX, (1 << 63) + r.randrange(1 << 33), r.randrange(1 << 63, W)))
            values = {"d": k, "hi": r.choice((k - 1, k - 1 - r.randrange(1 << 33), r.randrange(k))),
                      "lo": r.choice((0, MAX, r.randrange(W)))}
            self.assertTrue(any(holds(f, m, None, values) for f, m in seen), values)

    def test_a_wrong_specification_is_not_proved(self):
        def off_by_one(src):
            want = programs.counter_spec(src)
            return want if isinstance(want, Reject) else Accept({k: v + 1 for k, v in want.writes.items()})
        with self.assertRaises(Unproved):
            prove_spec(build("counter"), off_by_one)


def holds(facts, meaning, raw, values=None):
    values = dict(values or {})

    def value(p):
        total = 0
        for m, c in p.items():
            for name in m:
                if name not in values:
                    if name.startswith("in"):
                        values[name] = raw.word(int(name[2:]))
                    else:
                        op, a, b = meaning[name]
                        a, b = value(a), value(b)
                        if op == "floor" and b == 0:
                            return -1  # not this path
                        values[name] = a // b if op == "floor" else a | b
                c *= values[name]
            total += c
        return total
    return all(value(p) >= 0 for p in facts)


class RealVmTest(unittest.TestCase):
    """The model, the specifications and Solana's VM agree on sampled inputs."""

    def test_model_matches_specification(self):
        for name in PROGRAMS:
            draw, accepted = Draw(11), 0
            for _ in range(1500):
                raw = serialize(*draw.case(name))
                got = run_model(name, raw)
                self.assertEqual(got, run_spec(name, raw), name)
                accepted += got[0] == 0
            self.assertGreater(accepted, 100, name)

    def test_amm_specification_against_the_reference(self):
        """They differ in one place: which error a swap returns when reserve + net exceeds u64."""
        import draft_amm_reference as ref
        draw, differ = Draw(12), 0
        for _ in range(4000):
            accounts, ix = draw.draft_amm()
            if not accounts[0]["writable"]:
                continue
            state, order = struct.unpack("<3Q", accounts[0]["data"]), struct.unpack("<3Q", ix)
            try:
                want = 0, ref.process(state, order)
            except ref.Reject as error:
                want = error.code, None
            except ZeroDivisionError:
                want = ref.ERR_NO_LIQUIDITY, None
            out = programs.amm_spec(Bytes(serialize(accounts, ix)))
            got = (out.code, None) if isinstance(out, Reject) else (
                0, tuple(out.writes.get(96 + 8 * i, state[i]) for i in range(3)))
            if got != want:
                differ += 1
                self.assertEqual((got[0], want[0]), (ref.ERR_NO_LIQUIDITY, ref.ERR_SLIPPAGE))
        self.assertGreater(differ, 0)

    @unittest.skipUnless(find_spec("solders"), "needs solders")
    def test_model_matches_the_solana_vm(self):
        from solders.account import Account
        from solders.instruction import AccountMeta, Instruction
        from solders.keypair import Keypair
        from solders.litesvm import LiteSVM
        from solders.pubkey import Pubkey
        from solders.transaction import Transaction
        from solders.transaction_metadata import TransactionMetadata
        payer, signer = (Keypair.from_seed(hashlib.sha256(s).digest()) for s in (b"proof-payer", b"proof-signer"))
        other, program = Pubkey(b"d" * 32), Pubkey(PROGRAM_ID)
        for name in PROGRAMS:
            draw, vm = Draw(13), LiteSVM()
            vm.add_program(program, build(name))
            vm.airdrop(payer.pubkey(), 10**12)
            for i in range(120):
                accounts, ix = draw.case(name)
                for a, key in zip(accounts, (signer.pubkey(), other)):
                    if a["data"][40:72] == a["key"]:
                        a["data"] = a["data"][:40] + bytes(key) + a["data"][72:]
                    a["key"] = bytes(key)
                    a["signer"] = a["signer"] and key != other
                    vm.set_account(key, Account(1_000_000_000, a["data"], program, False, 0))
                raw = serialize(accounts, ix)
                code, logs, writes = run_model(name, raw)
                metas = [AccountMeta(Pubkey(a["key"]), bool(a["signer"]), bool(a["writable"])) for a in accounts]
                signers = [payer] + ([signer] if accounts and accounts[0]["signer"] else [])
                vm.expire_blockhash()
                tx = Transaction.new_signed_with_payer([Instruction(program, ix, metas)], payer.pubkey(), signers,
                                                       vm.latest_blockhash())
                result = vm.send_transaction(tx)
                ok = isinstance(result, TransactionMetadata)
                self.assertEqual(ok, code == 0, (name, i, result))
                if not ok:
                    self.assertEqual(result.err().err.code, code, name)
                elif logs:
                    self.assertIn("Program log: " + logs[0].decode(), result.logs())
                at = 96
                for a in accounts:
                    want = b"".join(struct.pack("<Q", writes.get(at + k, struct.unpack_from("<Q", a["data"], k)[0]))
                                    for k in range(0, len(a["data"]), 8))
                    self.assertEqual(vm.get_account(Pubkey(a["key"])).data, want, name)
                    at += len(a["data"]) + 10240 + 8 + 88


if __name__ == "__main__":
    unittest.main()
