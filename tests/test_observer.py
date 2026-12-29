"""The read-only observer, against a server made up here. Nothing leaves the machine."""
import base64
from concurrent.futures import ThreadPoolExecutor
import contextlib
import copy
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import logging
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock
import urllib.error
import urllib.request

try:
    from solders.hash import Hash
    from solders.instruction import AccountMeta, CompiledInstruction, Instruction
    from solders.keypair import Keypair
    from solders.message import Message, MessageHeader, MessageV0, MessageV1, TransactionConfig, to_bytes_versioned
    from solders.pubkey import Pubkey
    from solders.transaction import VersionedTransaction
except ImportError:
    raise unittest.SkipTest("needs solders")

from research.observer import observer as o
from research.observer.wire import Unreadable, parse

ROOT = Path(__file__).resolve().parents[1]
GENESIS = str(Hash(bytes([7]) * 32))
PAYER, OTHER, PROGRAM = Keypair.from_seed(bytes([1]) * 32), Keypair.from_seed(bytes([2]) * 32), Pubkey(bytes([9]) * 32)


def block_hash(slot):
    return Hash(hashlib.sha256(b"block %d" % slot).digest())


def sign(message, signers):
    return bytes(VersionedTransaction.populate(message, [k.sign_message(to_bytes_versioned(message)) for k in signers]))


def legacy(blockhash, data=b"hi", program=PROGRAM, signers=(PAYER, OTHER)):
    accounts = [AccountMeta(k.pubkey(), True, True) for k in signers]
    return sign(Message.new_with_blockhash([Instruction(program, data, accounts)], PAYER.pubkey(), blockhash), signers)


def version_0(blockhash):
    return sign(MessageV0.try_compile(PAYER.pubkey(), [Instruction(PROGRAM, b"v0", [])], [], blockhash), [PAYER])


def version_1(blockhash):
    message = MessageV1(MessageHeader(1, 0, 1), TransactionConfig(compute_unit_limit=1000, priority_fee=5), blockhash,
                        [PAYER.pubkey(), PROGRAM], [CompiledInstruction(1, b"v1", bytes([0]))])
    return sign(message, [PAYER])


def row(raw, fee=5000, err=None):
    return {"transaction": [base64.b64encode(raw).decode(), "base64"],
            "meta": {"err": err, "fee": fee, "preBalances": [10**9, 1], "postBalances": [10**9 - 5000, 1]}}


def chain(count, first=1000, transactions=lambda slot, previous: ()):
    """Blocks by slot. Every tenth slot is skipped."""
    blocks, parent, height = {}, first - 1, 500
    for slot in range(first, first + count):
        if slot % 10 == 9:
            continue
        blocks[slot] = {"blockHeight": height, "parentSlot": parent, "blockhash": str(block_hash(slot)), "blockTime": slot,
                        "previousBlockhash": str(block_hash(parent)), "transactions": [row(t) for t in transactions(slot, block_hash(parent))]}
        parent, height = slot, height + 1
    return blocks


class Fake:
    name, local = "fake", True

    def __init__(self, blocks, tip=None, genesis=GENESIS):
        self.blocks, self.tip, self.genesis = blocks, tip or max(blocks), genesis

    def __call__(self, method, *params):
        if method == "getGenesisHash":
            return self.genesis
        if method == "getSlot":
            return self.tip
        return [s for s in sorted(self.blocks) if params[0] <= s <= self.tip][:params[1]]

    def block(self, slot):
        return copy.deepcopy(self.blocks[slot])


class ObserverTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        self.pool = ThreadPoolExecutor(2)
        self.addCleanup(self.pool.shutdown)

    def ledger(self, name="a", genesis=GENESIS):
        ledger = o.Ledger(self.folder / name, genesis)
        self.addCleanup(ledger.close)
        return ledger

    def observer(self, rpc, name="a"):
        observer = o.Observer(rpc, self.folder / name)
        self.addCleanup(observer.ledger.close)
        return observer

    def follow(self, observer):
        while observer.step(self.pool):
            pass

    def rows(self, ledger, table="blocks"):
        return ledger.db.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()

    # Transactions

    def test_reads_all_formats_like_solders(self):
        for raw, version in ((legacy(block_hash(1)), "legacy"), (version_0(block_hash(1)), "0"), (version_1(block_hash(1)), "1")):
            with self.subTest(version):
                mine, theirs = parse(raw), VersionedTransaction.from_bytes(raw)
                self.assertEqual(mine.version, version)
                self.assertEqual(mine.message, to_bytes_versioned(theirs.message))
                self.assertEqual(mine.signatures, tuple(map(bytes, theirs.signatures)))
                self.assertEqual(mine.signers, tuple(map(bytes, theirs.message.account_keys[:len(theirs.signatures)])))
                self.assertEqual(mine.blockhash, bytes(block_hash(1)))
                self.assertFalse(mine.nonce)
                for size in range(len(raw)):
                    with self.assertRaises(Unreadable):
                        parse(raw[:size])
                with self.assertRaises(Unreadable):
                    parse(raw + b"\0")

    def test_every_changed_byte_is_noticed(self):
        for raw in (legacy(block_hash(1)), version_0(block_hash(1)), version_1(block_hash(1))):
            for at in range(len(raw)):
                bad = raw[:at] + bytes([raw[at] ^ 1]) + raw[at + 1:]
                seen, _, problems = o.check({"transactions": [row(bad)]}, None, set())
                self.assertTrue(problems, at)
                self.assertTrue(seen["unreadable"] or seen["signatures_invalid"], at)

    def test_what_is_checked(self):
        good, recent = legacy(block_hash(1)), {bytes(block_hash(1))}

        def problems(*rows, recent=recent, known=()):
            return o.check({"transactions": rows}, recent, set(known))[2]
        self.assertEqual(problems(row(good), row(version_0(block_hash(1)))), [])
        self.assertIn("already in a recent block", problems(row(good), row(good))[0])
        self.assertIn("already in a recent block", problems(row(good), known=[parse(good).signatures[0]])[0])
        self.assertIn("blockhash is not recent", problems(row(legacy(block_hash(2))))[0])
        self.assertEqual(problems(row(legacy(block_hash(2))), recent=None), [])
        self.assertIn("do not add up", problems(row(good, fee=5001))[0])
        nonce = legacy(block_hash(2), b"\x04\0\0\0", Pubkey(bytes(32)))
        self.assertTrue(parse(nonce).nonce)
        self.assertEqual(problems(row(nonce)), [])
        self.assertFalse(parse(legacy(block_hash(2), b"\x04\0\0\0")).nonce)

    # The chain

    def test_follows_skipped_slots_and_continues_after_a_stop(self):
        blocks = chain(400, transactions=lambda slot, previous: [version_0(previous)])
        whole = self.observer(Fake(blocks), "whole")
        rpc = Fake(blocks, tip=1001)
        parts = self.observer(rpc, "parts")
        for observer in (whole, parts):
            observer.rpc.tip = 1001
            self.follow(observer)
        for tip in (1077, 1150, 1290, 1398):
            rpc.tip = tip
            self.follow(parts)
            parts.ledger.close()
            parts = self.observer(rpc, "parts")
        whole.rpc.tip = 1398
        self.follow(whole)
        self.assertEqual(len(self.rows(whole.ledger)), 360)
        for table in ("blocks", "signatures", "totals", "problems"):
            self.assertEqual(sorted(self.rows(whole.ledger, table)), sorted(self.rows(parts.ledger, table)))
        self.assertEqual(whole.ledger.known, parts.ledger.known)
        self.assertEqual(len(whole.ledger.known), o.RECENT)
        totals = whole.status["totals"]
        self.assertEqual((totals["blockhash_not_checked"], totals["blockhash_recent"]), (o.MAX_AGE + 1, 360 - o.MAX_AGE - 1))
        self.assertEqual((whole.status["problems"], whole.status["gaps"], whole.status["slots_behind"]), (0, 0, 0))

    def test_a_block_that_does_not_fit_is_not_stored(self):
        blocks = chain(6)
        for change in ({"parentSlot": 1001}, {"previousBlockhash": str(block_hash(1))}, {"blockHeight": 504}):
            with self.subTest(change):
                ledger = self.ledger(next(iter(change)))
                for slot in (1000, 1001, 1002):
                    ledger.add(slot, blocks[slot])
                before = self.rows(ledger)
                with self.assertRaises(o.Broken):
                    ledger.add(1003, blocks[1003] | change)
                self.assertEqual(self.rows(ledger), before)
                ledger.add(1003, blocks[1003])

    def test_a_failed_write_changes_nothing(self):
        blocks = chain(6, transactions=lambda slot, previous: [version_0(previous)])
        ledger = self.ledger()
        ledger.add(1000, blocks[1000])
        ledger.db.execute("CREATE TRIGGER full BEFORE INSERT ON totals BEGIN SELECT RAISE(ABORT, 'full'); END")
        with self.assertRaises(o.sqlite3.Error):
            ledger.add(1001, blocks[1001])
        self.assertEqual((ledger.last[0], len(self.rows(ledger)), len(self.rows(ledger, "signatures"))), (1000, 1, 1))
        ledger.db.execute("DROP TRIGGER full")
        ledger.add(1001, blocks[1001])

    def test_a_long_gap_starts_a_new_segment(self):
        rpc = Fake(chain(7000), tip=1005)
        observer = self.observer(rpc)
        self.follow(observer)
        rpc.tip = 7000
        self.follow(observer)
        self.assertEqual((observer.status["slot"], observer.status["gaps"]), (7000, 1))
        self.assertLess(len(observer.ledger.hashes), 5)

    def test_a_block_that_does_not_fit_is_never_skipped(self):
        blocks = chain(7000)
        good, blocks[1003] = blocks[1003], blocks[1003] | {"previousBlockhash": str(block_hash(1))}
        rpc = Fake(blocks, tip=1001)
        observer = self.observer(rpc)
        self.follow(observer)
        for tip in (1005, 7000):
            rpc.tip = tip
            for _ in range(2):              # the second time after a restart
                with self.assertRaises(o.Broken):
                    self.follow(observer)
                self.assertEqual((observer.ledger.last[0], observer.ledger.last[3]), (1002, 1))
                observer.ledger.close()
                observer = self.observer(rpc)
        blocks[1003] = good
        rpc.tip = 1005
        self.follow(observer)
        self.assertEqual(observer.ledger.last[0], 1005)
        rpc.tip = 7000                      # an ordinary lag may be skipped again
        self.follow(observer)
        self.assertEqual((observer.status["slot"], observer.status["gaps"]), (7000, 1))

    def test_malformed_blocks_are_not_stored(self):
        blocks = chain(3)
        for n, change in enumerate(({"blockhash": "0OIl"}, {"blockhash": "abc"}, {"blockhash": None}, {"blockHeight": "500"}, {"blockHeight": None})):
            with self.subTest(change):
                ledger = self.ledger(f"bad {n}")
                with self.assertRaises((ValueError, TypeError)):
                    ledger.add(1000, blocks[1000] | change)
                self.assertEqual((self.rows(ledger), ledger.last), ([], None))
                ledger.add(1000, blocks[1000])
                self.assertEqual(self.ledger(f"bad {n}").last, ledger.last)

    def test_only_devnet_or_a_local_chain(self):
        with self.assertRaisesRegex(o.Refused, "mainnet"):
            o.Observer(Fake(chain(3), genesis=o.MAINNET), self.folder / "m")
        remote = Fake(chain(3))
        remote.local = False
        with self.assertRaisesRegex(o.Refused, "not devnet"):
            o.Observer(remote, self.folder / "r")
        self.ledger("x")
        with self.assertRaisesRegex(o.Refused, "another chain"):
            o.Ledger(self.folder / "x", o.DEVNET)

    # The server and the page

    @contextlib.contextmanager
    def server(self, answers):
        calls = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                calls.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                code, body, headers = answers(calls)
                self.send_response(code)
                for item in headers.items():
                    self.send_header(*item)
                self.end_headers()
                self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode())

            def log_message(self, *_):
                pass
        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/", calls
        finally:
            server.shutdown()
            server.server_close()

    def test_rpc_only_reads_and_slows_down_when_refused(self):
        replies = [(429, {}, {"Retry-After": "3"}), (200, b"{cut", {}), (200, {"error": {"code": -32004}}, {}), (200, {"result": 5}, {})]
        with self.server(lambda calls: replies[len(calls) - 1]) as (url, calls), mock.patch.object(o.time, "sleep") as sleep:
            rpc = o.Rpc(url)
            for method in ("sendTransaction", "requestAirdrop", "simulateTransaction", "getAccountInfo"):
                with self.assertRaises(ValueError):
                    rpc(method)
            self.assertEqual(calls, [])
            self.assertEqual(rpc("getSlot"), 5)
            self.assertEqual({c["method"] for c in calls}, {"getSlot"})
            self.assertLess(rpc.rate, rpc.most)
            self.assertIn(mock.call(3), sleep.mock_calls)

    def test_rpc_address(self):
        for url in ("http://api.devnet.solana.com", "ftp://x/", "file:///etc/passwd"):
            with self.assertRaises(o.Refused):
                o.Rpc(url)
        self.assertEqual(o.Rpc(o.PUBLIC).name, "api.devnet.solana.com")
        self.assertNotIn("private", o.Rpc("https://private.example/?key=private").name)

    def test_page(self):
        observer = self.observer(Fake(chain(5)))
        server = o.serve(observer, "127.0.0.1", 0)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def get(path):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}{path}") as reply:
                    return reply.status, reply.read().decode()
            except urllib.error.HTTPError as e:
                with e:
                    return e.code, e.read().decode()
        self.assertEqual(get("/health")[0], 503)
        self.follow(observer)
        self.assertEqual(get("/health"), (200, "ok"))
        status = json.loads(get("/status.json")[1])
        self.assertEqual((status["slot"], status["healthy"]), (1004, True))
        self.assertIn("does not vote", get("/")[1])
        self.assertIn('data-state="following"', get("/")[1])
        observer.stored_at -= o.QUIET + 1
        status = json.loads(get("/status.json")[1])
        self.assertTrue(status["healthy"] and status["seconds_since_block"] > o.QUIET)
        self.assertIn('data-state="waiting"', get("/")[1])
        observer.stored_at -= o.STALE
        self.assertEqual(get("/health"), (503, "stale"))
        self.assertIn('data-state="not following"', get("/")[1])
        observer.stored_at += o.QUIET + 1 + o.STALE
        observer.status = observer.status | {"slots_behind": o.NEAR + 1}
        self.assertIn('data-state="behind"', get("/")[1])
        for path, (source, _) in o.ASSETS.items():
            with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}{path}") as reply:
                self.assertEqual(reply.read(), source.read_bytes())
        for path in ("/observer.db", "/../observer.db", "/fonts/", "/brand/../tokens.css"):
            self.assertEqual(get(path)[0], 404)
        observer.status = observer.status | {"last_error": "<script>"}
        self.assertNotIn("<script>", get("/")[1])

    def test_killed_and_started_again(self):
        blocks = chain(300, transactions=lambda slot, previous: [version_0(previous)])

        def answers(calls):
            # The tip moves on with each block that is asked for.
            tip = min(1003 + 2 * sum(c["method"] == "getBlock" for c in calls), 1299)
            method, params = calls[-1]["method"], calls[-1]["params"]
            fake = Fake(blocks, tip)
            return 200, {"result": blocks[params[0]] if method == "getBlock" else fake(method, *params)}, {}
        with self.server(answers) as (url, _):
            command = [sys.executable, "-m", "research.observer.observer", "--data", str(self.folder), "--port", "0", "--rate", "400"]
            stored = 0
            for how in (signal.SIGKILL, signal.SIGKILL, signal.SIGTERM):
                process = subprocess.Popen(command, cwd=ROOT, env=os.environ | {"OBSERVER_RPC_URL": url}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                try:
                    goal = stored + 40
                    for _ in range(400):
                        with contextlib.suppress(o.sqlite3.Error), contextlib.closing(o.sqlite3.connect(self.folder / "observer.db")) as db:
                            stored = db.execute("SELECT count(*) FROM blocks").fetchone()[0]
                        if stored >= goal:
                            break
                        threading.Event().wait(0.05)
                    self.assertGreaterEqual(stored, goal)
                    process.send_signal(how)
                    self.assertEqual(process.wait(20), 0 if how == signal.SIGTERM else -how)
                finally:
                    process.kill()
                    process.wait()
            ledger = self.ledger(".")
            slots = [r[0] for r in self.rows(ledger)]
            self.assertEqual(slots, [s for s in sorted(blocks) if s >= slots[0]][:len(slots)])
            self.assertEqual(ledger.summary()["totals"]["blocks"], len(slots))
            self.assertEqual(ledger.summary()["problems"], 0)


if __name__ == "__main__":
    unittest.main()
